# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import format_date

DOCUMENT_MEDIUM = [
    ("printed", "Impreso"),
    ("electronic", "Electrónico (SIFEN)"),
    ("virtual", "Virtual (Marangatu / Tesakã)"),
]


class L10nPySupplierTimbrado(models.Model):
    """Timbrado de los comprobantes recibidos de un proveedor.

    Los timbrados propios, con su faja de numeración, son
    ``account.authorization``.
    """

    _name = "l10n_py.supplier.timbrado"
    _description = "Timbrado de Proveedor"
    _order = "date_to desc, id desc"

    name = fields.Char(string="Número de Timbrado", required=True, size=8)
    partner_id = fields.Many2one(
        "res.partner",
        string="Proveedor",
        required=True,
        index=True,
        ondelete="cascade",
        domain="['|', ('parent_id', '=', False), ('is_company', '=', True)]",
    )
    medium = fields.Selection(
        DOCUMENT_MEDIUM,
        string="Medio de Emisión",
        required=True,
        help="El timbrado de los comprobantes electrónicos no informa vencimiento.",
    )
    date_from = fields.Date(string="Inicio de Vigencia")
    date_to = fields.Date(
        string="Vencimiento", help="Obligatorio en los comprobantes impresos."
    )
    active = fields.Boolean(string="Activo", default=True)

    _name_partner_unique = models.Constraint(
        "unique(name, partner_id)",
        "Ese timbrado ya está cargado para el proveedor.",
    )

    @api.depends("name", "date_to")
    def _compute_display_name(self):
        for timbrado in self:
            name = timbrado.name or ""
            if timbrado.date_to:
                name = self.env._(
                    "%(name)s (vence %(date)s)",
                    name=name,
                    date=format_date(self.env, timbrado.date_to),
                )
            timbrado.display_name = name

    @api.constrains("name")
    def _check_name(self):
        for timbrado in self:
            if not re.fullmatch(r"[0-9]{8}", timbrado.name):
                raise ValidationError(
                    self.env._(
                        "El timbrado del proveedor debe tener exactamente 8 dígitos."
                    )
                )

    @api.constrains("medium", "date_from", "date_to")
    def _check_dates(self):
        for timbrado in self:
            if timbrado.medium == "printed" and not timbrado.date_to:
                raise ValidationError(
                    self.env._("Indique el vencimiento del timbrado %s.", timbrado.name)
                )
            if (
                timbrado.date_from
                and timbrado.date_to
                and timbrado.date_to < timbrado.date_from
            ):
                raise ValidationError(
                    self.env._(
                        "El vencimiento del timbrado %s es anterior a su inicio de "
                        "vigencia.",
                        timbrado.name,
                    )
                )

    @api.constrains("partner_id", "date_from", "date_to")
    def _check_moves(self):
        """Un cambio en el timbrado no puede dejar inválidas las facturas ya
        cargadas, tampoco las de otras compañías."""
        self.env["account.move"].sudo().search(
            [("l10n_py_supplier_timbrado_id", "in", self.ids)]
        )._check_l10n_py_supplier_timbrado()
