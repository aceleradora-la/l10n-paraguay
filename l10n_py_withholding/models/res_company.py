# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_py_iva_withholding_agent = fields.Selection(
        [
            ("designated", "Designada por la DNIT"),
            ("exporter", "Inscripta en el Registro de Exportadores"),
        ],
        string="Agente de retención de IVA",
        help="Vacío: la empresa no retiene IVA a proveedores del país.\n"
        "Designada: art. 38 del anexo al Decreto 3107/2019.\n"
        "Exportadora: art. 37 (texto del Decreto 6738/2022). Si la empresa reúne "
        "las dos condiciones se aplica la de exportadora (art. 7 de la RG 39/2020).",
    )
    l10n_py_withhold_non_residents = fields.Boolean(
        string="Retener el IVA a no residentes",
        default=True,
        help="Los contribuyentes del IRE Régimen General retienen el 100% del IVA "
        "de las operaciones gravadas de proveedores del exterior (art. 41 del "
        "anexo al Decreto 3107/2019), aunque no estén designados.",
    )
