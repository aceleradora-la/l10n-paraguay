# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Mejoras tomadas de OCA/l10n-paraguay 19.0: cuotas según los vencimientos,
líneas sin producto, dirección opcional, innominados y países."""

from odoo.tests import tagged

from .common import L10nPyEdiCommon


@tagged("post_install", "-at_install", "l10n_py")
class TestOcaImprovements(L10nPyEdiCommon):
    def _term(self, *lines):
        return self.env["account.payment.term"].create(
            {
                "name": "Plazo de prueba",
                "line_ids": [
                    (0, 0, {"value": "percent", "value_amount": pct, "nb_days": days})
                    for pct, days in lines
                ],
            }
        )

    def _errors(self, move):
        return "\n".join(move._l10n_py_check_edi_constraints())

    def test_uneven_instalments(self):
        """30 % a 30 días y 70 % a 60 días: cada cuota con su importe."""
        move = self._create_invoice(
            lines=[(self.product, 1, 100000, self.tax_10)],
            invoice_date="2026-01-15",
            invoice_payment_term_id=self._term((30, 30), (70, 60)).id,
        )
        credit = move._prepare_payment_condition()["credito"]
        self.assertEqual((credit["tipo"], credit["cuotas"]), (2, 2))
        self.assertEqual(credit["plazo"], "30 días")
        self.assertEqual(
            [(c["monto"], c["vencimiento"]) for c in credit["infoCuotas"]],
            [(30000, "2026-02-14"), (70000, "2026-03-16")],
        )

    def test_foreign_currency_instalment(self):
        usd = self.env.ref("base.USD")
        usd.active = True
        self.env["res.currency.rate"].create(
            {
                "currency_id": usd.id,
                "company_id": self.company.id,
                "name": "2026-01-01",
                "rate": 1 / 7000,
            }
        )
        move = self._create_invoice(
            lines=[(self.product, 1, 100.55, self.tax_10)],
            currency_id=usd.id,
            invoice_date="2026-01-15",
            invoice_payment_term_id=self._term((100, 30)).id,
        )
        (quota,) = move._prepare_payment_condition()["credito"]["infoCuotas"]
        self.assertEqual(quota["moneda"], "USD")
        self.assertAlmostEqual(float(quota["monto"]), 100.55, 2)

    def test_line_without_product(self):
        move = self._create_invoice(post=False)
        move.invoice_line_ids.write({"product_id": False, "name": "Servicio libre"})
        move.invoice_line_ids.price_unit = 110000
        move.action_post()
        self.assertNotIn("NCM", self._errors(move))
        (item,) = move._prepare_edi_document_data()["items"]
        self.assertEqual(item["codigo"], f"SERV-{move.invoice_line_ids.id}")

    def test_product_still_needs_ncm(self):
        self.product.l10n_py_ncm_code = False
        self.assertIn("NCM", self._errors(self._create_invoice()))

    def test_street_only_required_for_foreign_customers(self):
        (self.partner_contribuyente | self.partner_extranjero).street = False
        self.assertNotIn("dirección del cliente", self._errors(self._create_invoice()))
        foreign = self._create_invoice(partner=self.partner_extranjero)
        self.assertIn("dirección del cliente", self._errors(foreign))

    def test_innominado_over_threshold_with_number(self):
        """Un número cargado no convierte en identificado a un innominado."""
        self.partner_innominado.write(
            {"l10n_py_doc_type": "5", "l10n_py_doc_number": "0"}
        )
        move = self._create_invoice(
            partner=self.partner_innominado,
            lines=[(self.product, 1, 8000000, self.tax_10)],
        )
        self.assertIn("innominadas", self._errors(move))

    def test_country_alpha3(self):
        convert = self.env["account.move"]._get_country_alpha3
        self.assertEqual(convert(self.env.ref("base.hk")), "HKG")
        self.assertEqual(convert(self.env.ref("base.pa")), "PAN")
        self.assertEqual(convert(self.env["res.country"]), "PRY")
