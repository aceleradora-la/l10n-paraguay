# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import WithholdingCommon


@tagged("post_install", "-at_install")
class TestWithholdingCalculation(WithholdingCommon):
    def test_not_agent(self):
        """Una empresa no designada no retiene IVA a proveedores del país"""
        self.assertFalse(self.withheld(self.create_bill([(5000000, self.vat_10)])))

    def test_designated_agent(self):
        """Designada: 30% del IVA en ambas tasas"""
        self.company.l10n_py_iva_withholding_agent = "designated"
        bill = self.create_bill(
            [(2000000, self.vat_10), (1000000, self.vat_5), (500000, self.vat_0)]
        )
        self.assertEqual(
            self.withheld(bill),
            {
                self.chart_tax("py_ret_iva_30_10"): 60000,
                self.chart_tax("py_ret_iva_30_5"): 15000,
            },
        )

    def test_exporter(self):
        """Exportadora: 70% general, 30% si la tasa es menor al 10%"""
        self.company.l10n_py_iva_withholding_agent = "exporter"
        bill = self.create_bill([(2000000, self.vat_10), (1000000, self.vat_5)])
        self.assertEqual(
            self.withheld(bill),
            {
                self.chart_tax("py_ret_iva_70_10"): 140000,
                self.chart_tax("py_ret_iva_30_5"): 15000,
            },
        )
        bill.l10n_py_iva_withholding_regime = "agricultural_transport"
        self.assertEqual(self.withheld(bill)[self.chart_tax("py_ret_iva_30_10")], 60000)
        bill.l10n_py_iva_withholding_regime = "agricultural"
        self.assertEqual(
            self.withheld(bill),
            {
                self.chart_tax("py_ret_iva_10_10"): 20000,
                self.chart_tax("py_ret_iva_10_5"): 5000,
            },
        )

    def test_monthly_threshold(self):
        """Ejemplo de la DNIT: la primera factura del mes no alcanza los 10
        jornales; la segunda sí, porque el mes se acumula"""
        self.company.l10n_py_iva_withholding_agent = "designated"
        first = self.create_bill([(800000, self.vat_10)], date="2026-07-05")
        self.assertFalse(self.withheld(first, "2026-07-10"))
        second = self.create_bill([(700000, self.vat_10)], date="2026-07-15")
        self.assertEqual(
            self.withheld(second), {self.chart_tax("py_ret_iva_30_10"): 21000}
        )
        # mes siguiente: vuelve a empezar
        third = self.create_bill([(700000, self.vat_10)], date="2026-08-03")
        self.assertFalse(self.withheld(third, "2026-08-10"))

    def test_threshold_ignores_exempt_and_refunds(self):
        self.company.l10n_py_iva_withholding_agent = "designated"
        bill = self.create_bill([(1000000, self.vat_10), (5000000, self.vat_0)])
        self.assertFalse(self.withheld(bill))
        other = self.create_bill([(1000000, self.vat_10)])
        self.assertTrue(self.withheld(other))
        self.create_bill(
            [(1000000, self.vat_10)],
            move_type="in_refund",
            l10n_latam_document_type_id=self.env.ref("l10n_py_account.dc_py_nc").id,
        )
        self.assertFalse(self.withheld(other))

    def test_threshold_boundary(self):
        """Diez jornales exactos ya se retienen"""
        self.company.l10n_py_iva_withholding_agent = "designated"
        below = self.create_bill([(1170769, self.vat_10)])
        self.assertFalse(self.withheld(below))
        exact = self.create_bill([(1170770, self.vat_10)], partner=self.supplier_2)
        self.assertTrue(self.withheld(exact))

    def test_threshold_foreign_currency(self):
        self.company.l10n_py_iva_withholding_agent = "designated"
        bill = self.create_bill([(1000, self.vat_10)], currency_id=self.usd.id)
        self.assertEqual(
            self.withheld(bill), {self.chart_tax("py_ret_iva_30_10"): 30.0}
        )
        small = self.create_bill(
            [(100, self.vat_10)], partner=self.supplier_2, currency_id=self.usd.id
        )
        self.assertFalse(self.withheld(small))

    def test_missing_daily_wage(self):
        self.company.l10n_py_iva_withholding_agent = "designated"
        bill = self.create_bill([(5000000, self.vat_10)], date="2024-07-05")
        with self.assertRaisesRegex(UserError, "jornal"):
            self.withheld(bill, "2024-07-10")

    def test_exemptions(self):
        self.company.l10n_py_iva_withholding_agent = "designated"
        bill = self.create_bill([(5000000, self.vat_10)])
        self.supplier.l10n_py_iva_withholding_exemption = "utility"
        self.assertFalse(self.withheld(bill))
        # entre exportadores no se retiene, pero una designada sí
        self.supplier.l10n_py_iva_withholding_exemption = "exporter"
        self.assertTrue(self.withheld(bill))
        self.company.l10n_py_iva_withholding_agent = "exporter"
        self.assertFalse(self.withheld(bill))
        # constancia vencida
        self.supplier.l10n_py_iva_withholding_exemption = "certificate"
        self.supplier.l10n_py_withholding_exemption_date = "2026-07-19"
        self.assertTrue(self.withheld(bill))
        self.supplier.l10n_py_withholding_exemption_date = "2026-07-20"
        self.assertFalse(self.withheld(bill))

    def test_non_resident(self):
        """No residente: 100% del IVA sin mínimo, más el INR configurado"""
        inr = self.chart_tax("py_ret_inr_10")
        self.foreign_supplier.with_company(
            self.company
        ).l10n_py_renta_withholding_tax_id = inr
        bill = self.create_bill([(100000, self.vat_10)], partner=self.foreign_supplier)
        self.assertEqual(bill.l10n_py_renta_withholding_tax_id, inr)
        self.assertEqual(
            self.withheld(bill),
            {
                self.chart_tax("py_ret_iva_100_10"): 10000,
                inr: self.pyg.round(1000 * inr.l10n_py_withholding_percentage),
            },
        )
        self.company.l10n_py_withhold_non_residents = False
        self.assertEqual(list(self.withheld(bill)), [inr])

    def test_new_company_gets_taxes(self):
        """El plan de cuentas carga los impuestos en cada empresa nueva"""
        company = self._create_company(
            name="Otra empresa PY", country_id=self.env.ref("base.py").id
        )
        taxes = self.env["account.tax"].search(
            [("company_id", "=", company.id), ("l10n_py_withholding_type", "!=", False)]
        )
        self.assertEqual(len(taxes), 29)
        lines = taxes.repartition_line_ids.filtered(
            lambda line: line.repartition_type == "tax"
        )
        self.assertTrue(all(lines.mapped("account_id")))

    def test_percentages_consistent(self):
        """La alícuota contable equivale al porcentaje que informa Tesakã"""
        taxes = self.env["account.tax"].search(
            [
                ("company_id", "=", self.company.id),
                ("l10n_py_withholding_type", "!=", False),
            ]
        )
        for tax in taxes:
            factor = (
                int(tax.l10n_py_withholding_iva_rate) / 100
                if tax.l10n_py_withholding_type == "iva"
                else 1
            )
            self.assertAlmostEqual(
                -tax.amount, tax.l10n_py_withholding_percentage * factor, 4, tax.name
            )
