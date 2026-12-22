# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

from odoo import fields, models


class L10nLatamDocumentType(models.Model):
    _inherit = "l10n_latam.document.type"

    l10n_py_rg90_code = fields.Char(
        string="Código RG 90",
        size=3,
        help="Código del tipo de comprobante en el registro de comprobantes de "
        "Marangatu (Tabla 4 de la especificación técnica). Vacío: el "
        "comprobante no va a los libros de IVA ni al registro.",
    )
    l10n_py_purchase_only = fields.Boolean(
        string="Solo en Compras",
        help="El tipo de documento no se ofrece en las facturas de cliente.",
    )

    def _format_document_number(self, document_number):
        """Completa con ceros los números ###-###-####### de proveedores.

        Un formato distinto se acepta tal cual: tickets y despachos no lo usan.
        El registro de la RG 90 lo controla al exportar.
        """
        self.ensure_one()
        if self.country_id.code != "PY" or not document_number:
            return super()._format_document_number(document_number)
        match = re.fullmatch(
            r"(\d{1,3})-(\d{1,3})-(\d{1,7})", document_number.replace(" ", "")
        )
        if not match:
            return document_number
        establishment, point, number = match.groups()
        return f"{establishment.zfill(3)}-{point.zfill(3)}-{number.zfill(7)}"
