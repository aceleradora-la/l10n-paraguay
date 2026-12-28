# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError


class L10nPyEdiEvent(models.Model):
    _inherit = "l10n_py.edi.event"

    remission_id = fields.Many2one(
        "l10n_py.remission",
        string="Nota de remisión",
        index=True,
        ondelete="cascade",
    )

    @api.depends("remission_id")
    def _compute_name(self):
        res = super()._compute_name()
        labels = dict(self._fields["event_type"]._description_selection(self.env))
        for event in self.filtered("remission_id"):
            event.name = (
                f"{labels[event.event_type]} - {event.remission_id.display_name}"
            )
        return res

    def _check_cancel_allowed(self, cdc):
        if not self.remission_id:
            return super()._check_cancel_allowed(cdc)
        if self.remission_id.l10n_py_cdc != cdc:
            raise UserError(
                self.env._(
                    "El CDC del evento no coincide con el de la nota de remisión."
                )
            )
        return self.remission_id._edi_check_cancel_allowed()

    def _apply_result(self, result):
        state = super()._apply_result(result)
        if self.remission_id and self.event_type == "cancel":
            self.remission_id._edi_apply_cancel_state(state)
        return state
