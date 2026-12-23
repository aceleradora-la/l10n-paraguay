# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class Vehicle(models.Model):
    """Vehículo de traslado, propio o de un transportista."""

    _name = "l10n_py.vehicle"
    _description = "Vehículo de traslado (Paraguay)"
    _order = "brand, number"
    _rec_names_search = ["number", "brand"]

    vehicle_type = fields.Char(
        string="Tipo",
        size=10,
        required=True,
        default="Camión",
        help="Entre 4 y 10 caracteres: Camión, Camioneta, Remolque, Tracto...",
    )
    brand = fields.Char(string="Marca", size=10, required=True)
    identification_type = fields.Selection(
        [
            ("2", "Matrícula (chapa)"),
            ("1", "Número de identificación (RUA o chasis)"),
        ],
        string="Identificación",
        required=True,
        default="2",
    )
    number = fields.Char(string="Número", required=True)
    additional_data = fields.Char(string="Datos adicionales", size=20)
    carrier_id = fields.Many2one(
        "res.partner",
        string="Transportista",
        help="Vacío si el vehículo es de la empresa.",
    )
    driver_id = fields.Many2one("res.partner", string="Chofer habitual")
    company_id = fields.Many2one("res.company", string="Compañía")
    active = fields.Boolean(default=True)

    @api.depends("brand", "number")
    def _compute_display_name(self):
        for vehicle in self:
            vehicle.display_name = " ".join(
                part for part in (vehicle.brand, vehicle.number) if part
            )

    @api.constrains("vehicle_type", "number", "identification_type")
    def _check_identification(self):
        for vehicle in self:
            if len((vehicle.vehicle_type or "").strip()) < 4:
                raise ValidationError(
                    self.env._(
                        "El tipo de vehículo debe tener entre 4 y 10 caracteres."
                    )
                )
            size = len(re.sub(r"[\s-]", "", vehicle.number or ""))
            if vehicle.identification_type == "2" and not 6 <= size <= 7:
                raise ValidationError(
                    self.env._(
                        "La matrícula debe tener 6 o 7 caracteres, sin contar guiones."
                    )
                )
            if size > 20:
                raise ValidationError(
                    self.env._(
                        "El número de identificación admite hasta 20 caracteres."
                    )
                )
