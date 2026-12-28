# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models
from odoo.exceptions import ValidationError


class NumberInutilization(models.Model):
    _inherit = "l10n_py.number.inutilization"

    @api.constrains("number_from", "number_to", "authorization_id")
    def _check_no_used_remissions(self):
        """Solo se inutiliza el número de una remisión anulada sin aprobar."""
        for rec in self:
            used = (
                self.env["l10n_py.remission"]
                .sudo()
                .search(
                    [
                        ("authorization_id", "=", rec.authorization_id.id),
                        ("number_first", "<=", rec.number_to),
                        ("number_last", ">=", rec.number_from),
                        "|",
                        ("state", "!=", "cancelled"),
                        ("l10n_py_edi_status", "!=", "rejected"),
                    ]
                )
            )
            if used:
                raise ValidationError(
                    self.env._(
                        "El rango incluye números usados en notas de remisión: %s.",
                        ", ".join(used.mapped("display_name")),
                    )
                )
