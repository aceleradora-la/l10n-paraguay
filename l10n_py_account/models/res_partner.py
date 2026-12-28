# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    l10n_py_supplier_timbrado_ids = fields.One2many(
        "l10n_py.supplier.timbrado", "partner_id", string="Timbrados del Proveedor"
    )
