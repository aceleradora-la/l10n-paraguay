from lxml import etree

from odoo.tests import tagged

from odoo.addons.l10n_py_account.tests.common import OtherCountriesCommon


@tagged("post_install", "-at_install", "l10n_py")
class TestEdiOtherCountries(OtherCountriesCommon):
    def _toolbar_actions(self, companies):
        move = self.env["account.move"].with_context(allowed_company_ids=companies.ids)
        views = move.get_views([(False, "form")], {"toolbar": True})["views"]
        return {action["id"] for action in views["form"]["toolbar"].get("action", [])}

    def test_sifen_wizards_in_action_menu(self):
        action = self.env.ref("l10n_py_edi_base.action_l10n_py_edi_cancel_wizard")
        self.assertNotIn(action.id, self._toolbar_actions(self.company_br))
        self.assertIn(action.id, self._toolbar_actions(self.company_py))

    def test_invoice_buttons_depend_on_country(self):
        arch = etree.fromstring(
            self.env["account.move"].get_view(view_type="form")["arch"]
        )
        for name in ("action_send_edi", "action_preview_xml", "action_preview_kude"):
            button = arch.xpath(f"//header/button[@name='{name}']")[0]
            self.assertTrue(button.get("invisible").startswith("country_code != 'PY'"))

    def test_kude_report_only_for_paraguay(self):
        report = self.env.ref("l10n_py_edi_base.action_kude_report")
        journal = self.env["account.journal"].create(
            {
                "name": "Ventas BR",
                "code": "VBR",
                "type": "general",
                "company_id": self.company_br.id,
            }
        )
        move = self.env["account.move"].create({"journal_id": journal.id})
        self.assertFalse(report.get_valid_action_reports("account.move", move.ids))
