# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from psycopg2 import IntegrityError

from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged
from odoo.tools import mute_logger

from .common import L10nPyEdiCommon


@tagged("post_install", "-at_install", "l10n_py")
class TestEconomicActivity(L10nPyEdiCommon):
    def _add(self, *activities):
        self.company.l10n_py_economic_activity_ids = [
            (0, 0, {"sequence": sequence, "code": code, "name": name})
            for sequence, code, name in activities
        ]

    def test_company_form(self):
        with Form(self.company) as company_form:
            with company_form.l10n_py_economic_activity_ids.new() as activity:
                activity.code = "49230"
                activity.name = "Transporte de carga"
        self.assertEqual(
            self.company.l10n_py_economic_activity_ids.mapped("code"),
            ["46510", "49230"],
        )

    def test_maximum(self):
        self._add(*[(20, f"1000{n}", f"Actividad {n}") for n in range(8)])
        with self.assertRaises(ValidationError):
            self._add((20, "10009", "Actividad 10"))

    def test_invalid_code(self):
        for code in ("46.510", "465 10", "123456789", "4651a"):
            with self.assertRaises(ValidationError):
                self._add((20, code, "Inválida"))

    @mute_logger("odoo.sql_db")
    def test_duplicated_code(self):
        with self.assertRaises(IntegrityError):
            self._add((20, "46510", "Repetida"))
            self.env.flush_all()

    def test_same_code_in_other_company(self):
        company = self.env["res.company"].create(
            {
                "name": "Otra empresa",
                "l10n_py_economic_activity_ids": [
                    (0, 0, {"code": "46510", "name": "Comercio al por mayor"})
                ],
            }
        )
        self.assertEqual(company.l10n_py_economic_activity_ids.code, "46510")

    def test_required_to_issue(self):
        move = self._create_invoice()
        message = "Configure al menos una actividad económica en la empresa"
        self.assertNotIn(message, move._l10n_py_check_edi_constraints())
        self.company.l10n_py_economic_activity_ids.unlink()
        self.assertIn(message, move._l10n_py_check_edi_constraints())

    def test_kude(self):
        self._add((1, "10101", "Elaboración de alimentos"))
        move = self._create_invoice()
        html = self.env["ir.qweb"]._render(
            "l10n_py_edi_base.kude_report_template", {"docs": move}
        )
        self.assertLess(
            html.index("Elaboración de alimentos"),
            html.index("Comercio al por mayor"),
        )
