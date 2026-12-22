# l10n_py_edi_base/models/res_company.py

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

# SIFEN admite hasta 9 actividades por emisor (gActEco)
MAX_ECONOMIC_ACTIVITIES = 9


class ResCompany(models.Model):
    _inherit = "res.company"

    # ============== CAMPOS EDI PARAGUAY ==============

    l10n_py_ruc = fields.Char(
        string="RUC",
        size=8,
        help="Registro Único del Contribuyente sin dígito verificador",
    )

    l10n_py_dv = fields.Char(
        string="DV",
        size=1,
        compute="_compute_dv",
        store=True,
        help="Dígito Verificador del RUC",
    )

    l10n_py_ruc_full = fields.Char(
        string="RUC Completo",
        compute="_compute_ruc_full",
        store=True,
        help="RUC con dígito verificador",
    )

    l10n_py_edi_auto_contingency = fields.Boolean(
        string="Contingencia automática",
        help="Si SIFEN no responde (error de transporte reintentable), los documentos "
        "quedan emitidos en contingencia (firmados, con SIFEN directo) y se "
        "transmiten después por el cron.",
    )
    l10n_py_trade_name = fields.Char(
        string="Nombre Fantasía",
        help="Nombre comercial o de fantasía de la empresa",
    )

    l10n_py_economic_activity_ids = fields.One2many(
        "l10n_py.economic.activity",
        "company_id",
        string="Actividades Económicas",
        help="Actividades de la constancia de RUC. La primera es la principal. "
        "Se informan todas en los documentos electrónicos.",
    )

    # ============== CAMPOS DE UBICACIÓN (RELACIONADOS) ==============

    l10n_py_department_code = fields.Integer(
        string="Código Departamento SET",
        related="partner_id.l10n_py_department_code",
        store=True,
        readonly=True,
        help="Código del departamento según SET",
    )

    l10n_py_district_code = fields.Integer(
        string="Código Distrito SET",
        help="Código del distrito según SET",
    )

    l10n_py_city_code = fields.Char(
        string="Código Ciudad SET",
        related="partner_id.l10n_py_city_code",
        store=True,
        readonly=True,
        help="Código de la ciudad según SET",
    )

    # ============== CONSTRAINTS ==============

    @api.constrains("l10n_py_economic_activity_ids")
    def _check_l10n_py_economic_activity_ids(self):
        for company in self:
            if len(company.l10n_py_economic_activity_ids) > MAX_ECONOMIC_ACTIVITIES:
                raise ValidationError(
                    _(
                        "SIFEN admite hasta %s actividades económicas por empresa.",
                        MAX_ECONOMIC_ACTIVITIES,
                    )
                )

    # ============== COMPUTE METHODS ==============

    @api.depends("l10n_py_ruc")
    def _compute_dv(self):
        """Calcular dígito verificador del RUC"""
        for company in self:
            if company.l10n_py_ruc:
                company.l10n_py_dv = self._calculate_dv(company.l10n_py_ruc)
            else:
                company.l10n_py_dv = False

    @api.depends("l10n_py_ruc", "l10n_py_dv")
    def _compute_ruc_full(self):
        """Calcular RUC completo con DV"""
        for company in self:
            if company.l10n_py_ruc and company.l10n_py_dv:
                company.l10n_py_ruc_full = f"{company.l10n_py_ruc}-{company.l10n_py_dv}"
            else:
                company.l10n_py_ruc_full = False

    # ============== PRIVATE METHODS ==============

    @staticmethod
    def _calculate_dv(ruc, base_max=11):
        """Calcular dígito verificador del RUC paraguayo (Módulo 11, base 11).

        Algoritmo SET: recorrer los dígitos de DERECHA a IZQUIERDA aplicando
        pesos cíclicos 2..11; si resto > 1 → DV = 11 - resto, si no → 0.
        Ej.: RUC 80094016 → DV 4.
        """
        if not ruc:
            return False
        ruc = "".join(filter(str.isdigit, str(ruc)))
        if len(ruc) < 6:
            return False

        total = 0
        k = 2
        for ch in reversed(ruc):
            if k > base_max:
                k = 2
            total += int(ch) * k
            k += 1
        resto = total % 11
        dv = 11 - resto if resto > 1 else 0
        return str(dv)
