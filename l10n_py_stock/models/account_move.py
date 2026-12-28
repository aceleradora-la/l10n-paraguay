# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models


class AccountMove(models.Model):
    _inherit = "account.move"

    @api.model
    def _l10n_py_last_used_number(self, auth):
        """Las notas de remisión consumen números del mismo timbrado."""
        return max(
            super()._l10n_py_last_used_number(auth),
            self.env["l10n_py.remission"]._last_used_number(auth),
        )
