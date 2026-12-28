# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import new_test_user

from odoo.addons.l10n_py_edi_base.tests.common import (
    L10nPyEdiCommon,
    MockConnectorMixin,
)
from odoo.addons.l10n_py_stock.tests.common import RemissionMixin

CDC = "07800094017001002000010122026122312345678901"


@tagged("post_install", "-at_install")
class TestRemissionEdi(RemissionMixin, MockConnectorMixin, L10nPyEdiCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_mock_connector()
        cls._setup_remission(mode="electronic")

    def _sign(self, data):
        self.signed_data = data
        return {"cdc": CDC, "xml": "<rDE>firmado</rDE>", "qr": "https://qr.test"}

    def _patch(self, *results, **overrides):
        """Conector que firma localmente y responde ``results`` en orden."""
        self.sent = []
        queue = list(results)

        def send_document(connector, data):
            self.sent.append(data)
            result = queue.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        overrides["sign_document"] = lambda connector, data: self._sign(data)
        self._patch_connector(
            {"deferred": True}, send_document=send_document, **overrides
        )

    def _rejected(self):
        return self.Connector._make_result(
            "rejected", errors=[("1263", "Nombre inválido", "sifen")]
        )

    def _error(self):
        return self.Connector._make_result(
            "error", errors=[("", "sin conexión")], retryable=True
        )

    # --- emisión --------------------------------------------------------

    def test_issue_and_approve(self):
        self._patch(self._ok(cdc=CDC))
        remission = self._create_remission()
        action = remission.action_issue()
        self.assertEqual(remission.l10n_py_edi_status, "accepted")
        self.assertEqual(remission.l10n_py_cdc, CDC)
        self.assertEqual(remission.l10n_py_edi_protocol, "555")
        self.assertTrue(remission.l10n_py_edi_approval_date)
        # se transmite el mismo XML firmado
        self.assertEqual(self.sent[0]["xmlFirmado"], "<rDE>firmado</rDE>")
        self.assertEqual(
            action["report_name"], "l10n_py_stock_edi.report_remission_kude"
        )

    def test_kude(self):
        self._patch(self._ok(cdc=CDC))
        remission = self._create_remission(dangerous_goods=True)
        remission.action_issue()
        report = remission._get_report()
        html = report._render_qweb_html(report.report_name, remission.ids)[0].decode()
        for text in (
            "NOTA DE REMISIÓN ELECTRÓNICA",
            "001-002-0000101",
            "0780 0094 0170",
            "REPRESENTACIÓN GRÁFICA DE UN DOCUMENTO ELECTRÓNICO",
            "Carga Peligrosa",
            "data:image/png;base64",
        ):
            self.assertIn(text, html)

    def test_data(self):
        self._patch(self._ok(cdc=CDC))
        picking = self._create_picking(quantity=2, serials=("SN-1", "SN-2"))
        remission = self._create_remission(picking, cold_chain=True)
        remission.action_issue()
        data = self.signed_data
        self.assertEqual(data["tipoDocumento"], 7)
        self.assertEqual(data["numero"], "0000101")
        self.assertEqual(data["cliente"]["ruc"], "80012345")
        self.assertEqual(data["remision"]["motivo"], 1)
        self.assertEqual(
            data["remision"]["fechaEstimada"],
            fields.Date.to_string(self.Remission._today() + relativedelta(day=31)),
        )
        self.assertEqual(data["informacionFiscal"], "Mercaderías con cadena de Frío")
        self.assertEqual(data["transporte"]["entregas"][0]["direccion"], "Ruta 7 km 4")
        self.assertEqual(
            data["transporte"]["transportista"]["ruc"], self.company.l10n_py_ruc
        )
        self.assertEqual(
            data["transporte"]["transportista"]["choferDocumento"], "3456789"
        )
        self.assertEqual(
            [item["cantidad"] for item in data["items"]],
            [2, 2],
        )
        self.assertIn("SN-1, SN-2", data["items"][1]["informacionAdicional"])

    def test_long_serial_lists_are_split(self):
        self._patch(self._ok(cdc=CDC))
        serials = [f"HIKMICRO-2026-{i:06d}" for i in range(60)]
        remission = self._create_remission(
            self._create_picking(quantity=0, serials=serials)
        )
        items = remission._prepare_edi_items()
        self.assertGreater(len(items), 1)
        self.assertEqual(sum(item["cantidad"] for item in items), 60)
        text = " ".join(item["informacionAdicional"] for item in items)
        for serial in serials:
            self.assertIn(serial, text)
        self.assertTrue(all(len(item["informacionAdicional"]) <= 500 for item in items))

    def test_stock_user_issues_without_accounting_access(self):
        self._patch(self._ok(cdc=CDC))
        user = new_test_user(
            self.env,
            login="deposito_edi",
            groups="stock.group_stock_user",
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
        )
        picking = self._create_picking().with_user(user)
        remission = self.Remission.with_user(user).browse(
            picking.action_l10n_py_remission()["res_id"]
        )
        remission.kilometers = 5
        remission.action_issue()
        self.assertEqual(remission.l10n_py_edi_status, "accepted")
        remission.action_print()

    def test_approved_invoice_is_associated(self):
        invoice = self._create_invoice(post=True)
        self._patch(self._ok(cdc=CDC))
        remission = self._create_remission(estimated_invoice_date=False)
        remission.invoice_ids = invoice
        with self.assertRaisesRegex(UserError, "no está aprobada"):
            remission.action_issue()
        invoice.write({"l10n_py_edi_status": "accepted", "l10n_py_cdc": "1" * 44})
        remission.action_issue()
        self.assertEqual(
            self.signed_data["documentosAsociados"],
            [{"tipoAsociacion": 1, "cdc": "1" * 44}],
        )
        self.assertNotIn("fechaEstimada", self.signed_data["remision"])

    def test_from_sale_order_with_approved_invoice(self):
        self._patch(self._ok(cdc=CDC))
        self.goods.write({"invoice_policy": "order", "taxes_id": False})
        self.goods.property_account_income_id = self.account_income
        order = self.env["sale.order"].create(
            {
                "partner_id": self.customer.id,
                "partner_shipping_id": self.delivery_address.id,
                "warehouse_id": self.warehouse.id,
                "order_line": [
                    (0, 0, {"product_id": self.goods.id, "product_uom_qty": 2})
                ],
            }
        )
        self.env["stock.quant"]._update_available_quantity(
            self.goods, self.warehouse.lot_stock_id, 2
        )
        self.customer.property_account_receivable_id = self.account_receivable
        order.action_confirm()
        invoice = order._create_invoices()
        invoice.action_post()
        invoice.write({"l10n_py_edi_status": "accepted", "l10n_py_cdc": "2" * 44})
        picking = order.picking_ids
        picking.action_assign()
        picking.move_ids.picked = True
        picking._action_done()
        remission = self._create_remission(picking)
        self.assertEqual(remission.invoice_ids, invoice)
        self.assertEqual(remission.partner_id, self.customer)
        self.assertFalse(remission.estimated_invoice_date)
        remission.action_issue()
        self.assertEqual(self.signed_data["documentosAsociados"][0]["cdc"], "2" * 44)
        report = remission._get_report()
        html = report._render_qweb_html(report.report_name, remission.ids)[0].decode()
        self.assertIn("2" * 44, html)

    # --- validaciones ---------------------------------------------------

    def test_sifen_requirements(self):
        self._patch()
        self.customer.write({"vat": False, "l10n_py_doc_number": "X"})
        remission = self._create_remission(
            transport_mode="3",
            estimated_invoice_date=self.Remission._today()
            + relativedelta(months=1, day=1),
        )
        with self.assertRaises(UserError) as error:
            remission.action_issue()
        for text in ("RUC", "número de vuelo", "no puede pasar de este mes"):
            self.assertIn(text, str(error.exception))
        self.assertFalse(remission.number_first)

    def test_without_connector(self):
        self.connector.unlink()
        with self.assertRaisesRegex(UserError, "conector"):
            self._create_remission().action_issue()

    # --- errores --------------------------------------------------------

    def test_network_error_keeps_signed_document(self):
        self._patch(self._error(), self._ok(cdc=CDC))
        remission = self._create_remission()
        action = remission.action_issue()
        self.assertEqual(remission.state, "issued")
        self.assertEqual(remission.l10n_py_edi_status, "error")
        # el KuDE sale igual: el documento ya está firmado
        self.assertTrue(action)
        self.Remission._cron_edi()
        self.assertEqual(remission.l10n_py_edi_status, "accepted")
        self.assertEqual(self.sent[0], self.sent[1])

    def test_uncertain_send_is_queried_not_resent(self):
        status = {
            "result": self.Connector._make_result("processing"),
        }
        self._patch(
            ValueError("corte"), check_status=lambda connector, ref: status["result"]
        )
        remission = self._create_remission()
        with self.assertLogs("odoo.addons.l10n_py_edi_base", "ERROR"):
            remission.action_issue()
        self.assertEqual(remission.l10n_py_edi_status, "processing")
        self.Remission._cron_edi()
        self.assertEqual(remission.l10n_py_edi_status, "processing")
        status["result"] = self._ok(cdc=CDC)
        self.Remission._cron_edi()
        self.assertEqual(remission.l10n_py_edi_status, "accepted")
        self.assertEqual(len(self.sent), 1)

    def test_not_found_goes_back_to_send(self):
        missing = self.Connector._make_result("rejected")
        missing["not_found"] = True
        self._patch(
            self.Connector._make_result("processing", documents=[{"cdc": CDC}]),
            self._ok(cdc=CDC),
            check_status=lambda connector, ref: missing,
        )
        remission = self._create_remission()
        remission.action_issue()
        self.Remission._cron_edi()
        self.assertEqual(remission.l10n_py_edi_status, "error")
        self.Remission._cron_edi()
        self.assertEqual(remission.l10n_py_edi_status, "accepted")

    def test_rejected_is_corrected_with_same_number(self):
        self._patch(self._rejected(), self._ok(cdc=CDC))
        remission = self._create_remission()
        self.assertFalse(remission.action_issue())
        self.assertEqual(remission.l10n_py_edi_status, "rejected")
        self.assertIn("1263", remission.l10n_py_edi_message)
        with self.assertRaises(UserError):
            remission.action_print()
        code = remission.l10n_py_security_code
        remission.action_edi_correct()
        with self.assertRaises(UserError):
            remission.unlink()
        remission.kilometers = 40
        remission.action_issue()
        self.assertEqual(remission.l10n_py_edi_status, "accepted")
        self.assertEqual(remission.number_first, 101)
        self.assertEqual(remission.l10n_py_security_code, code)
        self.assertEqual(self.signed_data["remision"]["kilometros"], 40)

    def test_rejected_cancelled_and_number_inutilized(self):
        self._patch(self._rejected())
        remission = self._create_remission()
        remission.action_issue()
        vals = {
            "authorization_id": self.remission_auth.id,
            "number_from": 101,
            "number_to": 101,
            "motive": "Remisión rechazada",
        }
        with self.assertRaises(ValidationError):
            self.env["l10n_py.number.inutilization"].create(vals)
        remission._cancel("No se corrige")
        self.assertEqual(remission.state, "cancelled")
        self.env["l10n_py.number.inutilization"].create(vals)

    # --- cancelación ----------------------------------------------------

    def _approved(self, **overrides):
        self._patch(self._ok(cdc=CDC), **overrides)
        remission = self._create_remission()
        remission.action_issue()
        return remission

    def test_cancel(self):
        remission = self._approved(
            cancel_document=lambda connector, cdc, reason: self._ok(cdc=cdc)
        )
        remission._cancel("Entrega suspendida")
        self.assertEqual(remission.state, "cancelled")
        self.assertEqual(remission.l10n_py_edi_status, "cancelled")
        self.assertEqual(remission.l10n_py_edi_event_ids.state, "accepted")
        self.assertIn(remission.name, remission.l10n_py_edi_event_ids.name)

    def test_cancel_pending_then_confirmed(self):
        remission = self._approved(
            cancel_document=lambda connector, cdc, reason: self.Connector._make_result(
                "processing"
            ),
            check_status=lambda connector, ref: self._ok(cdc=ref, cancelled=True),
        )
        remission._cancel("Entrega suspendida")
        self.assertEqual(remission.state, "issued")
        self.assertEqual(remission.l10n_py_edi_status, "to_cancel")
        self.Remission._cron_edi()
        self.assertEqual(remission.state, "cancelled")
        self.assertEqual(remission.l10n_py_edi_event_ids.state, "accepted")

    def test_cancel_after_deadline(self):
        remission = self._approved()
        remission.l10n_py_edi_approval_date = fields.Datetime.now() - timedelta(
            hours=169
        )
        with self.assertRaisesRegex(UserError, "168 horas"):
            remission._cancel("Entrega suspendida")

    def test_cancel_not_transmitted(self):
        self._patch(self._error())
        remission = self._create_remission()
        remission.action_issue()
        with self.assertRaisesRegex(UserError, "aprobadas"):
            remission._cancel("Entrega suspendida")

    # --- correo ---------------------------------------------------------

    def test_mail(self):
        remission = self._approved()
        context = remission.action_edi_send_mail()["context"]
        attachments = self.env["ir.attachment"].browse(
            context["default_attachment_ids"]
        )
        self.assertEqual(attachments.mapped("name"), [f"KuDE_{CDC}.pdf", f"{CDC}.xml"])
        self.assertEqual(base64.b64decode(attachments[1].datas), b"<rDE>firmado</rDE>")
