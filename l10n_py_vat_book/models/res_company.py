# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_py_rg90_vat = fields.Boolean(
        string="Imputa al IVA",
        default=True,
        help="La empresa tiene la obligación 211 - IVA General.",
    )
    l10n_py_rg90_ire = fields.Boolean(
        string="Imputa al IRE",
        help="Marcar solo si la empresa liquida el IRE SIMPLE. No corresponde "
        "para el IRE GENERAL.",
    )
    l10n_py_rg90_irp = fields.Boolean(string="Imputa al IRP-RSP")
    l10n_py_rg90_unnamed_number = fields.Char(
        string="Identificación de Ventas sin Nombre",
        size=20,
        help="Número de identificación a informar para el tipo 15 (Sin Nombre). "
        "La especificación técnica lo exige, pero no indica qué valor usar.",
    )
