# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class RemissionCancel(models.TransientModel):
    _name = "l10n_py.remission.cancel"
    _description = "Anular Nota de Remisión"

    remission_id = fields.Many2one(
        "l10n_py.remission", required=True, ondelete="cascade"
    )
    reason = fields.Char(string="Motivo", required=True)

    def action_confirm(self):
        self.ensure_one()
        self.remission_id._cancel(self.reason)
        return {"type": "ir.actions.act_window_close"}
