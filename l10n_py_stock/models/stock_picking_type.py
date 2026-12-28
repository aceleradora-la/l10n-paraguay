# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class StockPickingType(models.Model):
    _inherit = "stock.picking.type"

    l10n_py_remission_mode = fields.Selection(
        [
            ("autoprinted", "Autoimpresor"),
            ("preprinted", "Preimpresa"),
        ],
        string="Nota de remisión",
        help="Paraguay: cómo se emite la nota de remisión de estas operaciones.\n"
        "* Autoimpresor: Odoo imprime el documento completo, con timbrado, número y "
        "copias. Requiere la autorización de autoimpresor de la DNIT.\n"
        "* Preimpresa: el papel de la imprenta ya trae encabezado, timbrado y número; "
        "Odoo imprime solo los datos variables y consume un número por hoja.\n"
        "Vacío: estas operaciones no emiten nota de remisión.",
    )
    l10n_py_remission_authorization_id = fields.Many2one(
        "account.authorization",
        string="Timbrado de remisión",
        domain="[('l10n_latam_document_type_id.code', '=', '7'),"
        " ('company_id', '=', company_id)]",
        check_company=True,
    )
    l10n_py_remission_vehicle_id = fields.Many2one(
        "l10n_py.vehicle",
        string="Vehículo habitual",
        check_company=True,
    )
    l10n_py_remission_copies = fields.Integer(
        string="Copias a imprimir",
        default=1,
        help="Juegos que salen por la impresora. Con papel autocopiativo alcanza uno.",
    )
    l10n_py_remission_lines_per_sheet = fields.Integer(
        string="Líneas por hoja",
        default=20,
        help="Renglones de mercadería que entran en una hoja del talonario. Cada hoja "
        "consume un número.",
    )
    l10n_py_remission_top_margin = fields.Integer(
        string="Margen superior (mm)",
        default=50,
        help="Alto del encabezado que ya trae impreso el papel.",
    )

    @api.constrains("l10n_py_remission_mode", "l10n_py_remission_authorization_id")
    def _check_l10n_py_remission_authorization(self):
        for picking_type in self:
            auth = picking_type.l10n_py_remission_authorization_id.sudo()
            if not picking_type.l10n_py_remission_mode:
                continue
            if not auth:
                raise ValidationError(
                    self.env._(
                        "Elija el timbrado de las notas de remisión en el tipo de "
                        "operación %s.",
                        picking_type.display_name,
                    )
                )
            if auth.l10n_latam_document_type_id.code != "7":
                raise ValidationError(
                    self.env._("El timbrado %s no es de notas de remisión.", auth.name)
                )

    @api.constrains(
        "l10n_py_remission_copies",
        "l10n_py_remission_lines_per_sheet",
        "l10n_py_remission_top_margin",
    )
    def _check_l10n_py_remission_layout(self):
        for picking_type in self:
            if (
                picking_type.l10n_py_remission_copies < 1
                or picking_type.l10n_py_remission_lines_per_sheet < 1
                or picking_type.l10n_py_remission_top_margin < 0
            ):
                raise ValidationError(
                    self.env._(
                        "Las copias y las líneas por hoja deben ser al menos 1, y el "
                        "margen no puede ser negativo."
                    )
                )
