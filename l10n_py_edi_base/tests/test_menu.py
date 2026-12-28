from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestEdiMenu(TransactionCase):
    def test_edi_menu_follows_accounting_app(self):
        """El menú EDI acompaña a Clientes cuando Enterprise lo cambia de app."""
        receivables = self.env.ref("account.menu_finance_receivables")
        accounting_app = self.env["ir.ui.menu"].create({"name": "Contabilidad"})
        receivables.parent_id = accounting_app
        edi_menus = self.env["ir.ui.menu"]
        for name in (
            "menu_l10n_py_edi_root",
            "menu_l10n_py_edi_logs",
            "menu_l10n_py_edi_events",
            "menu_edi_connector",
        ):
            edi_menus |= self.env.ref(f"l10n_py_edi_base.{name}")
        orphans = self.env["ir.ui.menu"].search(
            [
                ("id", "in", edi_menus.ids),
                ("id", "child_of", self.env.ref("account.menu_finance").id),
            ]
        )
        self.assertFalse(orphans)
        self.assertEqual(
            self.env["ir.ui.menu"].search_count(
                [
                    ("id", "in", edi_menus.ids),
                    ("id", "child_of", accounting_app.id),
                ]
            ),
            4,
        )
