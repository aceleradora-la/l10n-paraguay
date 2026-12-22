# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models

IVA_REGIMES = [
    ("general", "General"),
    ("agricultural", "Productos agrícolas (art. 90, num. 1, inc. d de la Ley)"),
    ("agricultural_transport", "Transporte de productos agrícolas"),
]


class ResPartner(models.Model):
    _inherit = "res.partner"

    l10n_py_iva_withholding_exemption = fields.Selection(
        [
            ("certificate", "Constancia de no retención"),
            ("utility", "Servicios públicos y telecomunicaciones"),
            ("public_entity", "Empresa pública o ente del Estado"),
            ("customs_broker", "Despachante de aduanas"),
            ("exporter", "Exportador (solo si la empresa también lo es)"),
            ("resimple", "Contribuyente del RESIMPLE"),
            ("bank", "Entidad bancaria o financiera (Ley 861/1996)"),
            ("special_regime", "Regímenes especiales (Dto. 3182/2019, arts. 93-95)"),
        ],
        string="Excepción de retención de IVA",
        help="Casos en que no se retiene IVA: art. 44 del anexo al Decreto "
        "3107/2019 y art. 9 de la RG 39/2020.",
    )
    l10n_py_withholding_exemption_date = fields.Date(
        string="Constancia vigente hasta",
        help="Después de esta fecha se vuelve a retener.",
    )
    l10n_py_iva_withholding_regime = fields.Selection(
        IVA_REGIMES,
        string="Operación habitual (retención de IVA)",
        default="general",
        help="Define el porcentaje de retención. Se puede cambiar en cada factura.",
    )
    l10n_py_renta_withholding_tax_id = fields.Many2one(
        "account.tax",
        string="Retención de renta",
        company_dependent=True,
        domain="[('l10n_py_withholding_type', '=', 'renta'),"
        " ('type_tax_use', '=', 'purchase')]",
        help="Concepto de IRE o INR que se retiene normalmente a este proveedor. "
        "Vacío: no se retiene renta. Se puede cambiar en cada factura.",
    )

    @api.model
    def _commercial_fields(self):
        return super()._commercial_fields() + [
            "l10n_py_iva_withholding_exemption",
            "l10n_py_withholding_exemption_date",
            "l10n_py_iva_withholding_regime",
            "l10n_py_renta_withholding_tax_id",
        ]

    def _l10n_py_tesaka_situation(self):
        """Situación del proveedor según Tesakã."""
        self.ensure_one()
        partner = self.commercial_partner_id
        if partner.l10n_py_ruc:
            return "CONTRIBUYENTE"
        if partner.country_id and partner.country_id.code != "PY":
            return "NO_RESIDENTE"
        return "NO_CONTRIBUYENTE"

    def _l10n_py_is_iva_withholding_exempt(self, company, date):
        self.ensure_one()
        partner = self.commercial_partner_id
        exemption = partner.l10n_py_iva_withholding_exemption
        if exemption == "exporter":
            return company.l10n_py_iva_withholding_agent == "exporter"
        if exemption == "certificate":
            limit = partner.l10n_py_withholding_exemption_date
            return not limit or date <= limit
        return bool(exemption)
