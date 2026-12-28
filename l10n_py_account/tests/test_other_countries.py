from lxml import etree

from odoo.tests import tagged

from .common import OtherCountriesCommon


@tagged("post_install", "-at_install", "l10n_py")
class TestOtherCountries(OtherCountriesCommon):
    """Lo de Paraguay no se muestra en compañías de otros países."""

    def _invoice_list_columns(self, companies):
        view = self.env.ref("account.view_invoice_tree")
        move = self.env["account.move"].with_context(allowed_company_ids=companies.ids)
        arch = etree.fromstring(move.get_view(view.id, "list")["arch"])
        return {
            node.get("name")
            for node in arch.xpath("//field[starts-with(@name, 'l10n_py_')]")
            if node.get("column_invisible") not in ("1", "True")
        }

    def test_invoice_list_columns(self):
        self.assertFalse(self._invoice_list_columns(self.company_br))
        self.assertIn(
            "l10n_py_full_invoice_number", self._invoice_list_columns(self.company_py)
        )
        self.assertTrue(self._invoice_list_columns(self.company_br + self.company_py))

    def test_form_pages_depend_on_country(self):
        for model, page in (
            ("account.journal", "l10n_py_edi_config"),
            ("account.move", "l10n_py_fiscal"),
        ):
            arch = etree.fromstring(self.env[model].get_view(view_type="form")["arch"])
            node = arch.xpath(f"//page[@name='{page}']")[0]
            self.assertIn("country_code != 'PY'", node.get("invisible", ""))
