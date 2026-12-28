from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install", "l10n_py")
class TestResCompany(TransactionCase):
    def test_new_company_has_no_default_country(self):
        """La base puede tener compañías de otros países: no se asume Paraguay."""
        company = self.env["res.company"].create({"name": "Compañía sin país"})
        self.assertFalse(company.country_id)
