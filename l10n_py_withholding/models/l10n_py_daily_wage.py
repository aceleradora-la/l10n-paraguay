# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError


class L10nPyDailyWage(models.Model):
    _name = "l10n_py.daily.wage"
    _description = "Jornal mínimo diario (Paraguay)"
    _order = "date_from desc"
    _rec_name = "date_from"

    date_from = fields.Date(string="Vigente desde", required=True)
    amount = fields.Integer(
        string="Jornal (Gs.)",
        required=True,
        help="Jornal mínimo para actividades diversas no especificadas en la capital.",
    )
    reference = fields.Char(string="Norma")

    _date_unique = models.Constraint(
        "unique(date_from)", "Ya hay un jornal cargado con esa fecha de vigencia."
    )
    _amount_positive = models.Constraint(
        "CHECK(amount > 0)", "El jornal debe ser mayor a cero."
    )

    @api.model
    def _get_amount(self, date):
        """Jornal vigente en ``date``. Sin dato no se puede saber si corresponde
        retener: se avisa en lugar de suponer un importe."""
        wage = self.sudo().search([("date_from", "<=", date)], limit=1)
        if not wage:
            raise UserError(
                self.env._(
                    "No hay un jornal mínimo cargado para el %(date)s. Cárguelo en "
                    "Contabilidad > Configuración > Paraguay > Jornales mínimos.",
                    date=fields.Date.to_string(date),
                )
            )
        return wage.amount
