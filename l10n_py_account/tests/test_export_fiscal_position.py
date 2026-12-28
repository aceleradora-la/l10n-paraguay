# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install", "l10n_py")
class TestExportFiscalPosition(AccountTestInvoicingCommon):
    @classmethod
    @AccountTestInvoicingCommon.setup_country("py")
    def setUpClass(cls):
        super().setUpClass()
        cls.chart = cls.env["account.chart.template"].with_company(cls.company)
        cls.position = cls.chart.ref("py_fiscal_position_ventas_exportacion")
        cls.exonerado = cls.chart.ref("py_tax_vat_exonerado_ventas")

    def test_affectation_from_chart(self):
        self.assertEqual(self.exonerado.l10n_py_iva_affectation, "2")
        for xmlid, expected in (
            ("py_tax_vat_10_ventas", ("1", "10")),
            ("py_tax_vat_5_compras", ("1", "5")),
            ("py_tax_vat_exento_ventas", ("3", "0")),
        ):
            tax = self.chart.ref(xmlid)
            self.assertEqual(
                (tax.l10n_py_iva_affectation, tax.l10n_py_iva_rate), expected
            )

    def test_maps_sale_vat_only(self):
        for xmlid in ("py_tax_vat_10_ventas", "py_tax_vat_5_ventas"):
            self.assertEqual(
                self.position.map_tax(self.chart.ref(xmlid)), self.exonerado
            )
        purchase = self.chart.ref("py_tax_vat_10_compras")
        self.assertEqual(self.position.map_tax(purchase), purchase)

    def test_never_applied_automatically(self):
        """Un cliente del exterior puede comprar en Paraguay con IVA."""
        self.assertFalse(self.position.auto_apply)
        foreigner = self.env["res.partner"].create(
            {"name": "Turista", "country_id": self.env.ref("base.br").id}
        )
        position = self.env["account.fiscal.position"].with_company(self.company)
        self.assertNotEqual(position._get_fiscal_position(foreigner), self.position)
