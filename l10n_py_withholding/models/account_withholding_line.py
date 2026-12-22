# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class AccountWithholdingLine(models.AbstractModel):
    _inherit = "account.withholding.line"

    l10n_py_move_id = fields.Many2one(
        "account.move",
        string="Factura",
        domain="[('move_type', '=', 'in_invoice'), ('state', '=', 'posted'),"
        " ('company_id', '=', company_id)]",
        help="Factura sobre la que se retiene: hay un comprobante por factura.",
    )

    @api.depends("source_tax_id", "tax_id", "base_amount")
    def _compute_amount(self):
        """Si el usuario cambia el impuesto propuesto, el importe se recalcula con
        el nuevo porcentaje en lugar de prorratear el original."""
        changed = self.filtered(
            lambda line: (
                line.l10n_py_move_id
                and line.source_tax_id
                and line.tax_id != line.source_tax_id
            )
        )
        for line in changed:
            currency = line.comodel_currency_id or line.comodel_company_currency_id
            line.amount = currency.round(
                line.base_amount * abs(line.tax_id.amount) / 100.0
            )
        return super(AccountWithholdingLine, self - changed)._compute_amount()
