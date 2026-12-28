# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import json

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import WithholdingCommon


@tagged("post_install", "-at_install")
class TestWithholdingCertificate(WithholdingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.l10n_py_iva_withholding_agent = "designated"

    def _certificate(self, lines=None, pay_vals=None, **vals):
        bill = self.create_bill(lines or [(2000000, self.vat_10)], **vals)
        return self.pay(bill, **(pay_vals or {})).l10n_py_certificate_ids

    def _export(self, certificates):
        action = certificates.action_export_tesaka()
        attachment = self.env["ir.attachment"].browse(
            int(action["url"].split("/")[-1].split("?")[0])
        )
        return json.loads(attachment.raw)

    def test_export(self):
        certificate = self._certificate(
            [(2000000, self.vat_10), (1000000, self.vat_5), (500000, self.vat_0)]
        )
        bill = certificate.move_id
        (data,) = self._export(certificate)
        self.assertEqual(certificate.state, "exported")
        self.assertEqual(
            {key: data["informado"][key] for key in ("situacion", "ruc", "dv")},
            {"situacion": "CONTRIBUYENTE", "ruc": "80012345", "dv": "0"},
        )
        self.assertEqual(
            data["transaccion"],
            {
                "condicionCompra": "CONTADO",
                "tipoComprobante": 1,
                "numeroComprobanteVenta": bill.l10n_latam_document_number,
                "fecha": "2026-07-05",
                "numeroTimbrado": "12345678",
            },
        )
        self.assertEqual(
            [(item["tasaAplica"], item["precioUnitario"]) for item in data["detalle"]],
            [("10", 2200000), ("5", 1050000), ("0", 500000)],
        )
        withholding = data["retencion"]
        self.assertEqual(withholding["fecha"], "2026-07-20")
        self.assertEqual(withholding["moneda"], "PYG")
        self.assertNotIn("tipoCambio", withholding)
        self.assertEqual(withholding["conceptoIva"], "IVA.1")
        self.assertEqual(withholding["ivaPorcentaje10"], 30)
        self.assertEqual(withholding["ivaPorcentaje5"], 30)
        self.assertFalse(withholding["retencionRenta"])

    def test_export_on_credit(self):
        certificate = self._certificate(
            invoice_payment_term_id=self.env.ref(
                "account.account_payment_term_30days"
            ).id
        )
        (data,) = self._export(certificate)
        self.assertEqual(data["transaccion"]["condicionCompra"], "CREDITO")
        self.assertEqual(data["transaccion"]["cuotas"], 1)

    def test_export_partial(self):
        """Un pago parcial informa solo la parte pagada"""
        certificate = self._certificate(pay_vals={"amount": 550000})
        (data,) = self._export(certificate)
        self.assertEqual(data["detalle"][0]["precioUnitario"], 550000)

    def test_export_partial_uneven(self):
        certificate = self._certificate(
            [(1234567, self.vat_10), (765433, self.vat_5)],
            pay_vals={"amount": 333333},
        )
        self.assertTrue(self._export(certificate))

    def test_export_usd(self):
        certificate = self._certificate(
            [(1000, self.vat_10)],
            pay_vals={"currency_id": self.usd.id},
            currency_id=self.usd.id,
        )
        (data,) = self._export(certificate)
        self.assertEqual(data["retencion"]["moneda"], "USD")
        self.assertEqual(data["retencion"]["tipoCambio"], 6500)
        self.assertEqual(data["detalle"][0]["precioUnitario"], 1100)

    def test_export_usd_bill_paid_in_pyg(self):
        certificate = self._certificate(
            [(1000, self.vat_10)],
            pay_vals={"currency_id": self.pyg.id},
            currency_id=self.usd.id,
        )
        (data,) = self._export(certificate)
        self.assertEqual(data["retencion"]["moneda"], "PYG")
        self.assertEqual(data["detalle"][0]["precioUnitario"], 7150000)

    def test_export_unsupported_currency(self):
        """El peso argentino no existe en Tesakã: se informa en guaraníes"""
        ars = self.env.ref("base.ARS")
        ars.active = True
        self.env["res.currency.rate"].create(
            {
                "name": "2026-01-01",
                "currency_id": ars.id,
                "company_id": self.company.id,
                "inverse_company_rate": 5.0,
            }
        )
        certificate = self._certificate(
            [(1000000, self.vat_10)],
            pay_vals={"currency_id": ars.id},
            currency_id=ars.id,
        )
        (data,) = self._export(certificate)
        self.assertEqual(data["retencion"]["moneda"], "PYG")
        self.assertEqual(data["detalle"][0]["precioUnitario"], 5500000)

    def test_export_non_resident(self):
        self.foreign_supplier.with_company(
            self.company
        ).l10n_py_renta_withholding_tax_id = self.chart_tax("py_ret_inr_13")
        certificate = self._certificate(partner=self.foreign_supplier)
        (data,) = self._export(certificate)
        self.assertEqual(data["informado"]["situacion"], "NO_RESIDENTE")
        self.assertEqual(data["informado"]["pais"], "US")
        self.assertEqual(
            data["informado"]["tipoIdentificacion"], "IDENTIFICACION_TRIBUTARIA"
        )
        self.assertEqual(data["transaccion"]["numeroTimbrado"], "0")
        self.assertEqual(data["retencion"]["conceptoIva"], "IVA.2")
        self.assertEqual(data["retencion"]["ivaPorcentaje10"], 100)
        self.assertEqual(data["retencion"]["rentaPorcentaje"], 15)

    def test_export_percentage_not_allowed(self):
        tax = self.chart_tax("py_ret_inr_15").search(
            [
                ("company_id", "=", self.company.id),
                ("l10n_py_withholding_percentage", "=", 10.5),
            ],
            limit=1,
        )
        self.foreign_supplier.with_company(
            self.company
        ).l10n_py_renta_withholding_tax_id = tax
        certificate = self._certificate(partner=self.foreign_supplier)
        with self.assertRaisesRegex(UserError, "a mano en Tesakã"):
            certificate.action_export_tesaka()

    def test_export_requires_timbrado(self):
        certificate = self._certificate(l10n_py_supplier_timbrado_id=False)
        with self.assertRaisesRegex(UserError, "timbrado"):
            certificate.action_export_tesaka()

    def test_export_detects_edited_amount(self):
        """Si se cambió el importe a mano, Tesakã emitiría otro valor"""
        bill = self.create_bill([(2000000, self.vat_10)])
        wizard = self.payment_wizard(bill)
        wizard.withholding_outstanding_account_id = self.outstanding_account
        wizard.withholding_line_ids.amount = 50000
        certificate = wizard._create_payments().l10n_py_certificate_ids
        self.assertEqual(certificate.amount_total, 50000)
        with self.assertRaisesRegex(UserError, "Tesakã calcularía"):
            certificate.action_export_tesaka()

    def _tesaka_file(self, certificate, number="001-001-0000018", **withholding):
        (data,) = self._export(certificate)
        data["retencion"]["retencionTotal"] = certificate.amount_total
        data["retencion"].update(withholding)
        content = [
            {
                "datos": data,
                "estado": "enviado",
                "recepcion": {
                    "numeroComprobante": number,
                    "numeroControl": "abc123",
                    "procesamientoCorrecto": True,
                },
            }
        ]
        return self.env["l10n_py.tesaka.import"].create(
            {
                "file": base64.b64encode(json.dumps(content).encode()),
                "company_id": self.company.id,
            }
        )

    def test_import_numbers(self):
        certificate = self._certificate()
        wizard = self._tesaka_file(certificate)
        wizard.action_import()
        self.assertRecordValues(
            certificate,
            [
                {
                    "state": "issued",
                    "number": "001-001-0000018",
                    "control_number": "abc123",
                }
            ],
        )
        # releer el mismo archivo no cambia nada
        action = wizard.action_import()
        self.assertEqual(action["params"]["type"], "success")

    def test_import_usd_total_in_pyg(self):
        certificate = self._certificate(
            [(1000, self.vat_10)],
            pay_vals={"currency_id": self.usd.id},
            currency_id=self.usd.id,
        )
        self._tesaka_file(certificate, retencionTotal=195000).action_import()
        self.assertEqual(certificate.state, "issued")

    def test_import_no_match(self):
        certificate = self._certificate()
        action = self._tesaka_file(certificate, retencionTotal=1).action_import()
        self.assertEqual(action["params"]["type"], "warning")
        self.assertEqual(certificate.state, "exported")

    def test_import_wrong_file(self):
        for content in (b"no es json", b'{"a": 1}', b"\xff\xfe"):
            wizard = self.env["l10n_py.tesaka.import"].create(
                {"file": base64.b64encode(content)}
            )
            with self.assertRaisesRegex(UserError, "formato de exportación"):
                wizard.action_import()

    def test_lifecycle(self):
        certificate = self._certificate()
        payment = certificate.payment_id
        with self.assertRaises(UserError):
            certificate.action_mark_issued()
        with self.assertRaises(ValidationError):
            certificate.number = "18"
        certificate.number = "001-001-0000018"
        certificate.action_mark_issued()
        with self.assertRaisesRegex(UserError, "Anúlelos primero"):
            payment.action_draft()
        with self.assertRaises(UserError):
            certificate.unlink()
        certificate.action_mark_cancelled()
        payment.action_draft()
        payment.action_post()
        self.assertEqual(payment.l10n_py_certificate_count, 1)
        self.assertEqual(len(payment.l10n_py_certificate_ids), 2)

    def test_draft_payment_cancels_pending(self):
        certificate = self._certificate()
        certificate.payment_id.action_draft()
        self.assertEqual(certificate.state, "cancelled")

    def test_report(self):
        certificate = self._certificate()
        render = self.env["ir.actions.report"]._render_qweb_html
        report = "l10n_py_withholding.report_withholding_certificate"
        self.assertIn("sin valor fiscal", render(report, certificate.ids)[0].decode())
        certificate.number = "001-001-0000018"
        certificate.action_mark_issued()
        html = render(report, certificate.ids)[0].decode()
        self.assertNotIn("sin valor fiscal", html)
        self.assertIn("001-001-0000018", html)
        self.assertIn(certificate.line_ids.tax_id.name, html)
