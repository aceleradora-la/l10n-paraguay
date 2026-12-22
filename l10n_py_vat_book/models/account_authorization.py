# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models

DOCUMENT_MEDIUM = [
    ("printed", "Impreso"),
    ("electronic", "Electrónico (SIFEN)"),
    ("virtual", "Virtual (Marangatu / Tesakã)"),
]


class AccountAuthorization(models.Model):
    _inherit = "account.authorization"

    l10n_py_document_medium = fields.Selection(
        DOCUMENT_MEDIUM,
        string="Medio de Emisión",
        required=True,
        default=lambda self: self._default_l10n_py_document_medium(),
        help="Los comprobantes electrónicos y virtuales no se incluyen en el "
        "archivo de la RG 90: se obtienen e imputan directamente en Marangatu.",
    )

    def _default_l10n_py_document_medium(self):
        # Con la facturación electrónica instalada, los timbrados son electrónicos
        return "electronic" if "l10n_py.edi.connector" in self.env else "printed"
