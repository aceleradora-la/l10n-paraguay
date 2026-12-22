# l10n_py_base/models/res_city.py

from odoo import fields, models


class City(models.Model):
    """Extensión de res.city para Paraguay con código SET.

    Este objeto extiende res.city para incluir el código SET
    (Subsecretaría de Estado de Tributación) necesario para
    documentos fiscales en Paraguay.
    """

    _inherit = "res.city"

    l10n_py_code = fields.Char(
        string="Código SET",
        size=4,
        help=("Código de la ciudad según SET (Subsecretaría de Estado de Tributación)"),
    )

    # Sin restricción de unicidad: las zonas de Asunción comparten el código 1
    l10n_py_set_name = fields.Char(
        string="Nombre SET",
        size=30,
        help="Descripción de la ciudad en el catálogo de la SET. Es la que se "
        "informa en los documentos electrónicos junto con el código.",
    )
