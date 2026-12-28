# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class StockPicking(models.Model):
    _inherit = "stock.picking"

    l10n_py_remission_ids = fields.One2many(
        "l10n_py.remission", "picking_id", string="Notas de remisión"
    )
    l10n_py_remission_id = fields.Many2one(
        "l10n_py.remission",
        string="Nota de remisión",
        compute="_compute_l10n_py_remission_id",
        help="La remisión vigente, sin contar las anuladas.",
    )
    l10n_py_remission_mode = fields.Selection(
        string="Modalidad de remisión",
        related="picking_type_id.l10n_py_remission_mode",
    )

    @api.depends("l10n_py_remission_ids.state")
    def _compute_l10n_py_remission_id(self):
        for picking in self:
            picking.l10n_py_remission_id = picking.l10n_py_remission_ids.filtered(
                lambda remission: remission.state != "cancelled"
            )[-1:]

    def action_l10n_py_remission(self):
        """Abre la remisión vigente; si no hay, prepara el borrador."""
        self.ensure_one()
        remission = self.l10n_py_remission_id
        if not remission:
            previous = self.l10n_py_remission_ids.sorted("id")[-1:]
            if previous:
                # Se anuló la anterior: la nueva parte de los mismos datos.
                remission = previous.copy()
            else:
                Remission = self.env["l10n_py.remission"]
                # Las facturas de la venta no son visibles para el depósito.
                remission = Remission.sudo().create(
                    Remission._prepare_from_picking(self)
                )
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Nota de remisión"),
            "res_model": "l10n_py.remission",
            "view_mode": "form",
            "res_id": remission.id,
        }
