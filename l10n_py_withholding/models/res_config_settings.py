# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    l10n_py_iva_withholding_agent = fields.Selection(
        related="company_id.l10n_py_iva_withholding_agent", readonly=False
    )
    l10n_py_withhold_non_residents = fields.Boolean(
        related="company_id.l10n_py_withhold_non_residents", readonly=False
    )
