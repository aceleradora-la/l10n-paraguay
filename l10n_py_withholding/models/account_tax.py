# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class AccountTax(models.Model):
    _inherit = "account.tax"

    l10n_py_withholding_type = fields.Selection(
        [("iva", "IVA"), ("renta", "Renta (IRE / INR)")],
        string="Retención paraguaya",
        help="Impuesto que se retiene. Vacío: no genera comprobante de retención.",
    )
    l10n_py_withholding_iva_rate = fields.Selection(
        [("10", "10%"), ("5", "5%")],
        string="Tasa de IVA retenida",
        help="Tasa de la operación sobre cuyo IVA se retiene.",
    )
    l10n_py_withholding_percentage = fields.Float(
        string="Porcentaje Tesakã",
        digits=(16, 5),
        help="Porcentaje que se informa en Tesakã: sobre el IVA incluido en el "
        "comprobante (30, 70, 100...) o, en renta, sobre el importe sin IVA.",
    )
    l10n_py_tesaka_concept = fields.Char(
        string="Concepto Tesakã",
        help="Código de la tabla de conceptos de la especificación técnica de "
        "importación de Tesakã (por ejemplo IVA.1 o RENTA_NO_RESIDENTE.10).",
    )
