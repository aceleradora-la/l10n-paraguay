# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class L10nPyEconomicActivity(models.Model):
    _name = "l10n_py.economic.activity"
    _description = "Actividad Económica de la Empresa"
    _order = "company_id, sequence, id"

    company_id = fields.Many2one(
        "res.company",
        string="Empresa",
        required=True,
        index=True,
        ondelete="cascade",
    )
    sequence = fields.Integer(string="Secuencia", default=10)
    code = fields.Char(
        string="Código",
        required=True,
        help="Código de la actividad según la constancia de RUC",
    )
    # SIFEN admite hasta 300 caracteres (dDesActEco)
    name = fields.Char(
        string="Descripción",
        size=300,
        required=True,
        help="Descripción de la actividad según la constancia de RUC",
    )

    _company_code_uniq = models.Constraint(
        "UNIQUE(company_id, code)",
        "La actividad económica ya está cargada en la empresa.",
    )

    @api.constrains("code")
    def _check_code(self):
        """Formato de cActEco"""
        for activity in self:
            if not re.fullmatch(r"[0-9A-Z]{1,8}", activity.code):
                raise ValidationError(
                    _(
                        "El código de actividad económica %s no es válido: debe "
                        "tener hasta 8 números o letras mayúsculas, sin espacios "
                        "ni signos.",
                        activity.code,
                    )
                )
