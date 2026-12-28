# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class StockPickingType(models.Model):
    _inherit = "stock.picking.type"

    l10n_py_remission_mode = fields.Selection(
        selection_add=[("electronic", "Electrónica (SIFEN)")],
        ondelete={"electronic": "set null"},
        help="Paraguay: cómo se emite la nota de remisión de estas operaciones.\n"
        "* Autoimpresor: Odoo imprime el documento completo, con timbrado, número y "
        "copias. Requiere la autorización de autoimpresor de la DNIT.\n"
        "* Preimpresa: el papel de la imprenta ya trae encabezado, timbrado y número; "
        "Odoo imprime solo los datos variables y consume un número por hoja.\n"
        "* Electrónica: Odoo firma el documento, lo transmite a SIFEN e imprime el "
        "KuDE que acompaña a la mercadería.\n"
        "Vacío: estas operaciones no emiten nota de remisión.",
    )
