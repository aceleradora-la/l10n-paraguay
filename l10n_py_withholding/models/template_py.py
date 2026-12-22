# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models

from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = "account.chart.template"

    @template("py", "account.tax.group")
    def _get_py_withholding_account_tax_group(self):
        return self._parse_csv("py", "account.tax.group", module="l10n_py_withholding")

    @template("py", "account.tax")
    def _get_py_withholding_account_tax(self):
        return self._parse_csv("py", "account.tax", module="l10n_py_withholding")
