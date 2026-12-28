# l10n_py_edi_base/models/account_move.py

import logging
import re
import secrets
import string
from datetime import datetime, timedelta, timezone

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

# ISO 3166-1 alpha-2 -> alpha-3 (tabla completa) para cPaisRec de SIFEN
_ALPHA2_TO_3 = {
    "AD": "AND",
    "AE": "ARE",
    "AF": "AFG",
    "AG": "ATG",
    "AI": "AIA",
    "AL": "ALB",
    "AM": "ARM",
    "AO": "AGO",
    "AQ": "ATA",
    "AR": "ARG",
    "AS": "ASM",
    "AT": "AUT",
    "AU": "AUS",
    "AW": "ABW",
    "AX": "ALA",
    "AZ": "AZE",
    "BA": "BIH",
    "BB": "BRB",
    "BD": "BGD",
    "BE": "BEL",
    "BF": "BFA",
    "BG": "BGR",
    "BH": "BHR",
    "BI": "BDI",
    "BJ": "BEN",
    "BL": "BLM",
    "BM": "BMU",
    "BN": "BRN",
    "BO": "BOL",
    "BQ": "BES",
    "BR": "BRA",
    "BS": "BHS",
    "BT": "BTN",
    "BV": "BVT",
    "BW": "BWA",
    "BY": "BLR",
    "BZ": "BLZ",
    "CA": "CAN",
    "CC": "CCK",
    "CD": "COD",
    "CF": "CAF",
    "CG": "COG",
    "CH": "CHE",
    "CI": "CIV",
    "CK": "COK",
    "CL": "CHL",
    "CM": "CMR",
    "CN": "CHN",
    "CO": "COL",
    "CR": "CRI",
    "CU": "CUB",
    "CV": "CPV",
    "CW": "CUW",
    "CX": "CXR",
    "CY": "CYP",
    "CZ": "CZE",
    "DE": "DEU",
    "DJ": "DJI",
    "DK": "DNK",
    "DM": "DMA",
    "DO": "DOM",
    "DZ": "DZA",
    "EC": "ECU",
    "EE": "EST",
    "EG": "EGY",
    "EH": "ESH",
    "ER": "ERI",
    "ES": "ESP",
    "ET": "ETH",
    "FI": "FIN",
    "FJ": "FJI",
    "FK": "FLK",
    "FM": "FSM",
    "FO": "FRO",
    "FR": "FRA",
    "GA": "GAB",
    "GB": "GBR",
    "GD": "GRD",
    "GE": "GEO",
    "GF": "GUF",
    "GG": "GGY",
    "GH": "GHA",
    "GI": "GIB",
    "GL": "GRL",
    "GM": "GMB",
    "GN": "GIN",
    "GP": "GLP",
    "GQ": "GNQ",
    "GR": "GRC",
    "GS": "SGS",
    "GT": "GTM",
    "GU": "GUM",
    "GW": "GNB",
    "GY": "GUY",
    "HK": "HKG",
    "HM": "HMD",
    "HN": "HND",
    "HR": "HRV",
    "HT": "HTI",
    "HU": "HUN",
    "ID": "IDN",
    "IE": "IRL",
    "IL": "ISR",
    "IM": "IMN",
    "IN": "IND",
    "IO": "IOT",
    "IQ": "IRQ",
    "IR": "IRN",
    "IS": "ISL",
    "IT": "ITA",
    "JE": "JEY",
    "JM": "JAM",
    "JO": "JOR",
    "JP": "JPN",
    "KE": "KEN",
    "KG": "KGZ",
    "KH": "KHM",
    "KI": "KIR",
    "KM": "COM",
    "KN": "KNA",
    "KP": "PRK",
    "KR": "KOR",
    "KW": "KWT",
    "KY": "CYM",
    "KZ": "KAZ",
    "LA": "LAO",
    "LB": "LBN",
    "LC": "LCA",
    "LI": "LIE",
    "LK": "LKA",
    "LR": "LBR",
    "LS": "LSO",
    "LT": "LTU",
    "LU": "LUX",
    "LV": "LVA",
    "LY": "LBY",
    "MA": "MAR",
    "MC": "MCO",
    "MD": "MDA",
    "ME": "MNE",
    "MF": "MAF",
    "MG": "MDG",
    "MH": "MHL",
    "MK": "MKD",
    "ML": "MLI",
    "MM": "MMR",
    "MN": "MNG",
    "MO": "MAC",
    "MP": "MNP",
    "MQ": "MTQ",
    "MR": "MRT",
    "MS": "MSR",
    "MT": "MLT",
    "MU": "MUS",
    "MV": "MDV",
    "MW": "MWI",
    "MX": "MEX",
    "MY": "MYS",
    "MZ": "MOZ",
    "NA": "NAM",
    "NC": "NCL",
    "NE": "NER",
    "NF": "NFK",
    "NG": "NGA",
    "NI": "NIC",
    "NL": "NLD",
    "NO": "NOR",
    "NP": "NPL",
    "NR": "NRU",
    "NU": "NIU",
    "NZ": "NZL",
    "OM": "OMN",
    "PA": "PAN",
    "PE": "PER",
    "PF": "PYF",
    "PG": "PNG",
    "PH": "PHL",
    "PK": "PAK",
    "PL": "POL",
    "PM": "SPM",
    "PN": "PCN",
    "PR": "PRI",
    "PS": "PSE",
    "PT": "PRT",
    "PW": "PLW",
    "PY": "PRY",
    "QA": "QAT",
    "RE": "REU",
    "RO": "ROU",
    "RS": "SRB",
    "RU": "RUS",
    "RW": "RWA",
    "SA": "SAU",
    "SB": "SLB",
    "SC": "SYC",
    "SD": "SDN",
    "SE": "SWE",
    "SG": "SGP",
    "SH": "SHN",
    "SI": "SVN",
    "SJ": "SJM",
    "SK": "SVK",
    "SL": "SLE",
    "SM": "SMR",
    "SN": "SEN",
    "SO": "SOM",
    "SR": "SUR",
    "SS": "SSD",
    "ST": "STP",
    "SV": "SLV",
    "SX": "SXM",
    "SY": "SYR",
    "SZ": "SWZ",
    "TC": "TCA",
    "TD": "TCD",
    "TF": "ATF",
    "TG": "TGO",
    "TH": "THA",
    "TJ": "TJK",
    "TK": "TKL",
    "TL": "TLS",
    "TM": "TKM",
    "TN": "TUN",
    "TO": "TON",
    "TR": "TUR",
    "TT": "TTO",
    "TV": "TUV",
    "TW": "TWN",
    "TZ": "TZA",
    "UA": "UKR",
    "UG": "UGA",
    "UM": "UMI",
    "US": "USA",
    "UY": "URY",
    "UZ": "UZB",
    "VA": "VAT",
    "VC": "VCT",
    "VE": "VEN",
    "VG": "VGB",
    "VI": "VIR",
    "VN": "VNM",
    "VU": "VUT",
    "WF": "WLF",
    "WS": "WSM",
    "YE": "YEM",
    "YT": "MYT",
    "ZA": "ZAF",
    "ZM": "ZMB",
    "ZW": "ZWE",
}

# l10n_py_doc_type / iTipIDRec: innominado
_DOC_TYPE_INNOMINADO = "5"


class AccountMove(models.Model):
    _inherit = "account.move"

    # ============== CAMPOS EDI PARAGUAY ==============

    l10n_py_emission_type = fields.Selection(
        [("1", "Normal"), ("2", "Contingencia")],
        string="Tipo de Emisión",
        default="1",
        required=True,
    )

    l10n_py_transaction_type = fields.Selection(
        [
            ("1", "Venta de mercadería"),
            ("2", "Prestación de servicios"),
            ("3", "Mixto (Venta de mercadería y servicios)"),
            ("4", "Venta de activo fijo"),
            ("5", "Venta de divisas"),
            ("6", "Compra de divisas"),
            ("7", "Promoción o entrega de muestras"),
            ("8", "Donación"),
            ("9", "Anticipo"),
            ("10", "Compra de productos"),
            ("11", "Compra de servicios"),
            ("12", "Venta de crédito fiscal"),
            ("13", "Muestras médicas (Art. 3 RG 24/2014)"),
        ],
        string="Tipo de Transacción",
        required=True,
        default="1",
    )

    l10n_py_presence_type = fields.Selection(
        [
            ("1", "Operación presencial"),
            ("2", "Operación electrónica"),
            ("3", "Operación telemarketing"),
            ("4", "Venta a domicilio"),
            ("5", "Operación bancaria"),
        ],
        string="Tipo de Presencia",
        default="1",
    )

    # Campos de respuesta EDI
    l10n_py_cdc = fields.Char(
        "CDC",
        readonly=True,
        copy=False,
        help="Código de Control del documento electrónico",
    )
    l10n_py_qr_code = fields.Binary("Código QR", readonly=True, copy=False)
    l10n_py_qr_string = fields.Char("String QR", readonly=True, copy=False)
    l10n_py_edi_xml = fields.Binary("XML Firmado", readonly=True, copy=False)
    l10n_py_edi_xml_filename = fields.Char("XML Filename", readonly=True, copy=False)
    l10n_py_kude_pdf = fields.Binary("KUDE (PDF)", readonly=True, copy=False)
    l10n_py_kude_filename = fields.Char("KUDE Filename", readonly=True, copy=False)
    # Registros ir.attachment que respaldan los Binary (res_field): son los
    # que se adjuntan al correo y los que se resguardan como comprobante.
    l10n_py_edi_xml_attachment_id = fields.Many2one(
        "ir.attachment",
        string="Adjunto XML",
        compute="_compute_l10n_py_edi_attachments",
    )
    l10n_py_kude_attachment_id = fields.Many2one(
        "ir.attachment",
        string="Adjunto KuDE",
        compute="_compute_l10n_py_edi_attachments",
    )

    l10n_py_edi_status = fields.Selection(
        [
            ("draft", "Borrador"),
            ("to_send", "Para Enviar"),
            ("sent", "Enviado"),
            ("processing", "Procesando"),
            ("accepted", "Aceptado"),
            ("accepted_obs", "Aceptado con observación"),
            ("rejected", "Rechazado"),
            ("to_cancel", "Cancelación en proceso"),
            ("cancelled", "Cancelado"),
            ("error", "Error"),
        ],
        string="Estado EDI",
        default="draft",
        readonly=True,
        copy=False,
        index=True,
    )

    l10n_py_edi_message = fields.Text("Mensaje EDI", readonly=True, copy=False)
    l10n_py_edi_errors = fields.Text(
        "Errores EDI",
        readonly=True,
        copy=False,
        help="Errores del último envío, un error por línea: código, mensaje y "
        "origen (sifen = rechazo de la DNIT; provider = error del intermediario "
        "o del transporte).",
    )
    l10n_py_edi_batch_id = fields.Char("ID de Lote", readonly=True, copy=False)
    l10n_py_edi_protocol = fields.Char(
        "Protocolo SIFEN",
        readonly=True,
        copy=False,
        help="Número de protocolo de autorización (dProtAut) devuelto por SIFEN",
    )
    l10n_py_edi_response_code = fields.Char(
        "Código de respuesta", readonly=True, copy=False, help="dCodRes de SIFEN"
    )
    l10n_py_edi_approval_date = fields.Datetime(
        "Fecha de aprobación",
        readonly=True,
        copy=False,
        help="Fecha/hora de aprobación por SIFEN (dFecProc). Desde aquí se "
        "cuentan los plazos de cancelación.",
    )
    l10n_py_edi_digest = fields.Char(
        "DigestValue", readonly=True, copy=False, help="DigestValue de la firma"
    )
    l10n_py_edi_retryable = fields.Boolean(
        "Reintentable", readonly=True, copy=False, default=False
    )
    l10n_py_security_code = fields.Char(
        "Código de Seguridad", size=9, readonly=True, copy=False
    )
    l10n_py_receipt_id = fields.Char("Receipt ID", help="ID único del sistema cliente")

    # Campos para contingencia
    l10n_py_contingency_motive = fields.Char("Motivo de Contingencia")
    l10n_py_edi_deferred = fields.Boolean(
        "Transmisión diferida",
        readonly=True,
        copy=False,
        index=True,
        help="El documento ya está firmado y su KuDE se puede entregar, pero "
        "todavía no se transmitió a SIFEN. La tarea programada transmite ese "
        "mismo XML cuando SIFEN vuelve a estar disponible.",
    )

    # Documentos asociados (Grupo H SIFEN)
    l10n_py_associated_document_ids = fields.One2many(
        "l10n_py.associated.document",
        "move_id",
        string="Documentos Asociados",
        help="Documentos asociados al DTE (Grupo H del SIFEN)",
    )

    # Operación comercial (Grupo D — gOpeCom)
    l10n_py_exchange_rate_condition = fields.Selection(
        [("1", "Global"), ("2", "Por Ítem")],
        string="Condición Tipo de Cambio",
        default="1",
        help="Condición del tipo de cambio (D015)",
    )

    # Tipo de pago (Grupo E — gPaConEIni)
    l10n_py_payment_type = fields.Selection(
        [
            ("1", "Efectivo"),
            ("2", "Cheque"),
            ("3", "Tarjeta de crédito"),
            ("4", "Tarjeta de débito"),
            ("5", "Transferencia"),
            ("6", "Giro"),
            ("7", "Billetera electrónica"),
            ("8", "Tarjeta empresarial"),
            ("9", "Vale"),
            ("10", "Retención"),
            ("11", "Anticipo"),
            ("12", "Valor fiscal"),
            ("13", "Valor comercial"),
            ("14", "Compensación"),
            ("15", "Permuta"),
            ("16", "Pago bancario"),
        ],
        string="Tipo de Pago",
        default="1",
        help="Tipo de pago para condición contado (E606)",
    )

    # Nota de crédito / débito (Grupo E — gCamNCDE)
    l10n_py_ncde_motive = fields.Selection(
        [
            ("1", "Devolución y ajuste de precios"),
            ("2", "Devolución"),
            ("3", "Descuento"),
            ("4", "Bonificación"),
            ("5", "Crédito incobrable"),
            ("6", "Recupero de costo"),
            ("7", "Recupero de gasto"),
            ("8", "Ajuste de precio"),
        ],
        string="Motivo de Emisión (E401)",
        default="1",
        help="Motivo de la nota de crédito o débito electrónica",
    )

    # Campos AFE — Autofactura Electrónica (Grupo E — gCamAE)
    l10n_py_afe_constancia_type = fields.Selection(
        [("1", "No contribuyente"), ("2", "Microproductor")],
        string="Tipo de Constancia (EA002)",
    )
    l10n_py_afe_constancia_number = fields.Char(
        string="Número de Constancia (EA004)",
        size=20,
    )
    l10n_py_afe_constancia_control = fields.Char(
        string="Número de Control (EA005)",
        size=20,
    )
    l10n_py_afe_vendor_nature = fields.Selection(
        [("1", "No contribuyente"), ("2", "Extranjero")],
        string="Naturaleza del Vendedor (E301)",
        default="1",
    )
    l10n_py_afe_vendor_doc_type = fields.Selection(
        [
            ("1", "Cédula paraguaya"),
            ("2", "Pasaporte"),
            ("3", "Cédula extranjera"),
            ("4", "Carnet de residencia"),
        ],
        string="Tipo Doc. Vendedor (EA006)",
    )
    l10n_py_afe_vendor_doc_number = fields.Char(
        string="Nro. Doc. Vendedor (EA008)",
        size=20,
    )
    l10n_py_afe_vendor_name = fields.Char(
        string="Nombre Vendedor (EA009)",
    )
    l10n_py_afe_vendor_address = fields.Char(
        string="Dirección Vendedor (EA010)",
    )
    l10n_py_afe_vendor_house = fields.Integer(
        string="Nro. Casa Vendedor (EA011)",
    )
    l10n_py_afe_vendor_department = fields.Integer(
        string="Departamento Vendedor (EA012)",
    )
    l10n_py_afe_vendor_district = fields.Integer(
        string="Distrito Vendedor (EA014)",
    )
    l10n_py_afe_vendor_city = fields.Integer(
        string="Ciudad Vendedor (EA016)",
    )
    l10n_py_afe_vendor_city_name = fields.Char(
        string="Nombre Ciudad Vendedor",
        help="Nombre de la ciudad tal como figura en el catálogo de SIFEN. "
        "Vacío: se busca por código en las ciudades cargadas.",
    )
    l10n_py_afe_provision_address = fields.Char(
        string="Dirección Provisión (EA018)",
    )
    l10n_py_afe_provision_department = fields.Integer(
        string="Departamento Provisión (EA019)",
    )
    l10n_py_afe_provision_district = fields.Integer(
        string="Distrito Provisión (EA021)",
    )
    l10n_py_afe_provision_city = fields.Integer(
        string="Ciudad Provisión (EA023)",
    )
    l10n_py_afe_provision_city_name = fields.Char(
        string="Nombre Ciudad Provisión",
        help="Nombre de la ciudad tal como figura en el catálogo de SIFEN. "
        "Vacío: se busca por código en las ciudades cargadas.",
    )

    # Campo auxiliar para visibilidad en la vista
    l10n_py_doc_type_code = fields.Char(
        compute="_compute_l10n_py_doc_type_code",
    )

    # Campos NRE (Nota de Remisión Electrónica — tipo 7)
    l10n_py_nre_motive = fields.Selection(
        [
            ("1", "Traslado por venta"),
            ("2", "Traslado por consignación"),
            ("3", "Traslado por exportación"),
            ("4", "Traslado por compra"),
            ("5", "Importación"),
            ("6", "Traslado por devolución"),
            ("7", "Traslado entre locales de la empresa"),
            ("8", "Traslado de bienes por transformación"),
            ("9", "Traslado de bienes para reparación"),
            ("10", "Traslado por emisor móvil"),
            ("11", "Exhibición o demostración"),
            ("12", "Participación en ferias"),
            ("13", "Traslado de encomienda"),
            ("14", "Decomiso"),
            ("99", "Otro"),
        ],
        string="Motivo de Remisión (E501)",
    )
    l10n_py_nre_motive_description = fields.Char(
        string="Descripción del Motivo (E502)",
        help="Obligatoria cuando el motivo es Otro",
    )
    l10n_py_nre_responsible = fields.Selection(
        [
            ("1", "Emisor de la factura"),
            ("2", "Poseedor de la factura y bienes"),
            ("3", "Empresa transportista"),
            ("4", "Despachante de aduanas"),
            ("5", "Agente de transporte o intermediario"),
        ],
        string="Responsable de la Remisión (E503)",
        default="1",
    )
    l10n_py_nre_km = fields.Integer(
        string="Kilómetros Estimados (E505)",
        help="Kilómetros estimados de recorrido",
    )

    l10n_py_nre_estimated_invoice_date = fields.Date(
        string="Fecha Estimada de Facturación (E506)",
        help="Fecha estimada de facturación para NRE sin factura asociada",
    )

    # Transporte (Grupo G SIFEN — NRE)
    l10n_py_transport_id = fields.Many2one(
        "l10n_py.transport",
        string="Datos de Transporte",
        help="Datos de transporte para Nota de Remisión (Grupo G SIFEN)",
    )

    # Campo prazo de transmissão
    l10n_py_transmission_deadline = fields.Datetime(
        string="Plazo de Transmisión",
        compute="_compute_transmission_deadline",
        store=True,
        help="Plazo máximo para transmitir el DTE (72 horas desde emisión)",
    )

    # ============== VIEWS ==============

    @api.model
    def get_views(self, views, options=None):
        """Quita del menú Acciones los asistentes de SIFEN si no hay ninguna
        compañía de Paraguay activa."""
        res = super().get_views(views, options)
        if self._l10n_py_is_active():
            return res
        sifen_action_ids = {
            self.env.ref(f"l10n_py_edi_base.{name}").id
            for name in (
                "action_l10n_py_edi_cancel_wizard",
                "action_l10n_py_edi_event_wizard",
                "action_l10n_py_edi_contingency_wizard",
            )
        }
        for view in res["views"].values():
            toolbar = view.get("toolbar", {})
            if "action" in toolbar:
                toolbar["action"] = [
                    action
                    for action in toolbar["action"]
                    if action["id"] not in sifen_action_ids
                ]
        return res

    # ============== LIFECYCLE METHODS ==============

    def _post(self, soft=True):
        """Estado EDI al confirmar. En ``_post`` para cubrir facturas generadas
        por código (POS, suscripciones), no solo el botón Confirmar."""
        res = super()._post(soft=soft)
        for move in self:
            if move._l10n_py_edi_is_applicable() and move.l10n_py_edi_status in (
                "draft",
                False,
            ):
                move.l10n_py_edi_status = "to_send"
        return res

    def _l10n_py_next_invoice_number(self, auth):
        """Salta los rangos de numeración inutilizados ante SIFEN."""
        number = super()._l10n_py_next_invoice_number(auth)
        ranges = (
            self.env["l10n_py.number.inutilization"]
            .sudo()
            .search([("authorization_id", "=", auth.id), ("state", "=", "accepted")])
        )
        moved = True
        while moved:
            moved = False
            for rng in ranges:
                if rng.number_from <= number <= rng.number_to:
                    number = rng.number_to + 1
                    moved = True
        return number

    def _l10n_py_edi_is_applicable(self):
        """¿Este asiento es un Documento Electrónico paraguayo?"""
        self.ensure_one()
        return (
            self.move_type in ("out_invoice", "out_refund")
            and self.company_id.country_id.code == "PY"
            and self.journal_id.l10n_latam_use_documents
        )

    def _l10n_py_edi_check_not_approved(self, action):
        for move in self:
            if move.l10n_py_edi_status in ("sent", "processing"):
                raise UserError(
                    _(
                        "El documento %(name)s fue transmitido y SIFEN todavía "
                        "no respondió: no se puede %(action)s. Consulte el "
                        "estado primero.",
                        name=move.display_name,
                        action=action,
                    )
                )
            if move.l10n_py_edi_status in ("accepted", "accepted_obs", "to_cancel"):
                raise UserError(
                    _(
                        "El documento %(name)s fue aprobado por SIFEN (CDC "
                        "%(cdc)s): no se puede %(action)s. Use el evento de "
                        "cancelación.",
                        name=move.display_name,
                        cdc=move.l10n_py_cdc,
                        action=action,
                    )
                )

    def button_draft(self):
        self._l10n_py_edi_check_not_approved(_("volver a borrador"))
        res = super().button_draft()
        # El documento puede cambiar: se descarta la copia firmada que esperaba
        # ser transmitida (el KuDE entregado deja de ser válido).
        for move in self.filtered("l10n_py_edi_deferred"):
            move.write(
                {
                    "l10n_py_edi_deferred": False,
                    "l10n_py_edi_xml": False,
                    "l10n_py_kude_pdf": False,
                    "l10n_py_qr_string": False,
                    "l10n_py_qr_code": False,
                    "l10n_py_edi_message": False,
                }
            )
            move.message_post(
                body=_(
                    "Se descartó el documento firmado con transmisión diferida: el "
                    "KuDE entregado ya no es válido y hay que reemplazarlo."
                )
            )
        return res

    def button_cancel(self):
        self._l10n_py_edi_check_not_approved(_("cancelar por el flujo estándar"))
        return super().button_cancel()

    @api.model
    def _l10n_py_get_param(self, key, default):
        """Parámetro de configuración con valor por defecto
        (ver data/ir_config_parameter_data.xml)."""
        value = self.env["ir.config_parameter"].sudo().get_param(key)
        return value if value not in (None, "", False) else default

    @api.depends("invoice_date")
    def _compute_transmission_deadline(self):
        """Plazo máximo de transmisión: ``l10n_py.transmission_hours`` (72 h
        según MT v150 §6.2) desde el inicio del día de emisión."""
        hours = int(self._l10n_py_get_param("l10n_py.transmission_hours", 72))
        for move in self:
            if move.invoice_date:
                move.l10n_py_transmission_deadline = fields.Datetime.from_string(
                    str(move.invoice_date) + " 00:00:00"
                ) + relativedelta(hours=hours)
            else:
                move.l10n_py_transmission_deadline = False

    @api.depends("l10n_py_edi_xml", "l10n_py_kude_pdf")
    def _compute_l10n_py_edi_attachments(self):
        Attachment = self.env["ir.attachment"].sudo()
        for move in self:
            move.l10n_py_edi_xml_attachment_id = False
            move.l10n_py_kude_attachment_id = False
            if not move.id:
                continue
            attachments = Attachment.search(
                [
                    ("res_model", "=", "account.move"),
                    ("res_id", "=", move.id),
                    ("res_field", "in", ("l10n_py_edi_xml", "l10n_py_kude_pdf")),
                ]
            )
            for att in attachments:
                if att.res_field == "l10n_py_edi_xml":
                    move.l10n_py_edi_xml_attachment_id = att
                else:
                    move.l10n_py_kude_attachment_id = att

    def _l10n_py_get_edi_attachments(self):
        """Adjuntos fiscales del DE (XML firmado y KuDE) con nombre y mimetype
        correctos, para el correo y las descargas."""
        self.ensure_one()
        self._l10n_py_sync_attachment_names()
        return self.l10n_py_edi_xml_attachment_id | self.l10n_py_kude_attachment_id

    def _l10n_py_sync_attachment_names(self):
        """Los Binary con res_field se crean sin nombre útil: se alinean con
        los campos *_filename y el mimetype."""
        for move in self:
            for att, name, mimetype in (
                (
                    move.l10n_py_edi_xml_attachment_id,
                    move.l10n_py_edi_xml_filename,
                    "application/xml",
                ),
                (
                    move.l10n_py_kude_attachment_id,
                    move.l10n_py_kude_filename,
                    "application/pdf",
                ),
            ):
                if att and name and (att.name != name or att.mimetype != mimetype):
                    att.sudo().write({"name": name, "mimetype": mimetype})

    def write(self, vals):
        # Un XML aprobado por SIFEN es un comprobante: no se reemplaza.
        if "l10n_py_edi_xml" in vals and not self.env.context.get(
            "l10n_py_edi_replace_xml"
        ):
            for move in self:
                if (
                    move.l10n_py_edi_status in ("accepted", "accepted_obs", "cancelled")
                    and move.l10n_py_edi_xml
                    and move.l10n_py_edi_xml != vals["l10n_py_edi_xml"]
                    and vals.get("l10n_py_edi_status")
                    not in ("accepted", "accepted_obs")
                ):
                    raise UserError(
                        _(
                            "El XML de %s ya fue aprobado por SIFEN y no puede "
                            "reemplazarse."
                        )
                        % move.display_name
                    )
        return super().write(vals)

    @api.depends("l10n_latam_document_type_id")
    def _compute_l10n_py_doc_type_code(self):
        for move in self:
            move.l10n_py_doc_type_code = (
                move.l10n_latam_document_type_id.code
                if move.l10n_latam_document_type_id
                else ""
            )

    # ============== ONCHANGE METHODS ==============

    @api.onchange("invoice_line_ids")
    def _onchange_invoice_lines_transaction_type(self):
        """Auto-detectar tipo de transacción basado en los productos"""
        if self.invoice_line_ids:
            has_products = False
            has_services = False

            for line in self.invoice_line_ids.filtered(
                lambda line: line.display_type not in ("line_section", "line_note")
            ):
                if line.product_id:
                    if line.product_id.type in ["consu", "product"]:
                        has_products = True
                    elif line.product_id.type == "service":
                        has_services = True

            if has_products and has_services:
                self.l10n_py_transaction_type = "3"  # Mixto
            elif has_services:
                self.l10n_py_transaction_type = "2"  # Servicios
            else:
                self.l10n_py_transaction_type = "1"  # Mercadería

    # ============== CONSTRAINT METHODS ==============

    @api.constrains("l10n_py_security_code")
    def _check_security_code(self):
        for record in self:
            if record.l10n_py_security_code and len(record.l10n_py_security_code) != 9:
                raise ValidationError(
                    _("El código de seguridad debe tener exactamente 9 caracteres")
                )

    # ============== PRIVATE METHODS ==============

    def _generate_security_code(self):
        """Generar código de seguridad aleatorio de 9 dígitos"""
        return "".join(secrets.choice(string.digits) for _ in range(9))

    @staticmethod
    def _get_country_alpha3(country):
        """Convert res.country (ISO alpha-2) to ISO alpha-3 for SIFEN PaisType."""
        if not country or not country.code:
            return "PRY"
        return _ALPHA2_TO_3.get(country.code, country.code)

    def _prepare_edi_document_data(self):
        """Preparar datos del documento electrónico en formato JSON"""
        self.ensure_one()

        if not self.l10n_py_security_code:
            self.l10n_py_security_code = self._generate_security_code()

        # Obtener código de tipo de documento desde l10n_latam
        doc_type_code = "1"
        if self.l10n_latam_document_type_id:
            doc_type_code = self.l10n_latam_document_type_id.code or "1"

        # Datos del timbrado (Grupo B)
        # El número sale del timbrado del documento: sus datos (y no los del
        # diario) son los que deben ir en el DE.
        auth = self.l10n_py_authorization_id or self.journal_id.l10n_py_authorization_id
        timbrado_data = {}
        if auth:
            timbrado_data = {
                "timbrado": auth.name or "",
                "timbradoFechaInicio": (
                    auth.date_from.strftime("%Y-%m-%d") if auth.date_from else ""
                ),
                "timbradoFechaFin": (
                    auth.date_to.strftime("%Y-%m-%d") if auth.date_to else ""
                ),
            }

        # Construir estructura de datos según formato requerido
        document_data = {
            "tipoDocumento": int(doc_type_code),
            "establecimiento": (
                auth.establishment or self.journal_id.l10n_py_establishment or "001"
            ),
            "punto": auth.expedition_point or self.journal_id.l10n_py_point or "001",
            "numero": self._get_edi_sequence_number(),
            **timbrado_data,
            "descripcion": self.name or "",
            "observacion": self.narration or "",
            "fecha": (
                self.invoice_date.strftime("%Y-%m-%dT%H:%M:%S")
                if self.invoice_date
                else fields.Datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
            ),
            "tipoEmision": int(self.l10n_py_emission_type),
            "tipoTransaccion": int(self.l10n_py_transaction_type),
            "tipoImpuesto": 1,  # IVA
            "moneda": self.currency_id.name,
            "condicionTipoCambio": int(self.l10n_py_exchange_rate_condition or "1"),
            "tipoCambio": self._l10n_py_get_exchange_rate(),
            "receiptId": (self.l10n_py_receipt_id or f"{self.company_id.id}-{self.id}"),
            "codigoSeguridadAleatorio": self.l10n_py_security_code,
            "cliente": self._prepare_customer_data(),
            "factura": {"presencia": int(self.l10n_py_presence_type)},
            "condicion": self._prepare_payment_condition(),
            "items": self._prepare_invoice_lines(),
        }

        # Agregar datos de usuario emisor si existe
        if self.user_id:
            document_data["usuario"] = {
                "documentoTipo": 1,  # Cédula
                "documentoNumero": self.user_id.partner_id.vat or "",
                "nombre": self.user_id.name,
                "cargo": self.user_id.function or "Vendedor",
            }

        # Documentos asociados (Grupo H)
        if self.l10n_py_associated_document_ids:
            document_data["documentosAsociados"] = self._prepare_associated_documents()

        # Motivo de la nota de crédito / débito
        if doc_type_code in ("5", "6"):
            document_data["motivoEmision"] = int(self.l10n_py_ncde_motive or "1")

        # Campos NRE (tipo=7)
        if doc_type_code == "7":
            document_data["remision"] = {
                "motivo": int(self.l10n_py_nre_motive or "1"),
                "motivoDescripcion": self.l10n_py_nre_motive_description or "",
                "responsable": int(self.l10n_py_nre_responsible or "1"),
                "kilometros": self.l10n_py_nre_km,
            }
            if self.l10n_py_nre_estimated_invoice_date:
                document_data["remision"]["fechaEstimada"] = (
                    self.l10n_py_nre_estimated_invoice_date.strftime("%Y-%m-%d")
                )

        # Campos AFE (tipo=4) — Autofactura Electrónica
        if doc_type_code == "4":
            document_data["autofactura"] = self._prepare_autofactura_data()
            # El receptor de una autofactura es la propia empresa; el vendedor
            # va en el grupo gCamAE.
            document_data["cliente"] = self._l10n_py_prepare_afe_receiver_data()

        # Transporte (tipo=7 — NRE)
        if doc_type_code == "7" and self.l10n_py_transport_id:
            document_data["transporte"] = self._prepare_transport_data()

        # Totales SIFEN
        document_data["totales"] = {
            "totalExento": self.l10n_py_amount_exempt,  # F002
            "totalExonerado": self.l10n_py_amount_exonerated,  # F003
            "totalDescuento": self.l10n_py_amount_discount,  # dTotDesc
            "redondeo": self.l10n_py_amount_rounding,  # dRedon
            "totalGravado5": self.l10n_py_amount_subtotal_5,  # F004
            "totalGravado10": self.l10n_py_amount_subtotal_10,  # F005
            "totalOperacion": self.l10n_py_total_operation,  # F008
            "totalIva": self.l10n_py_amount_iva_total,  # F014
            "liquidacionIva5": self.l10n_py_amount_iva_5,  # F015
            "liquidacionIva10": self.l10n_py_amount_iva_10,  # F016
            "baseGravada5": self.l10n_py_base_5,  # F018
            "baseGravada10": self.l10n_py_base_10,  # F019
            "totalBaseGravada": self.l10n_py_base_total,  # F020
        }
        document_data["totales"]["totalPYG"] = self.l10n_py_amount_total_pyg  # F023

        return document_data

    def _prepare_associated_documents(self):
        """Preparar datos de documentos asociados para JSON EDI."""
        docs = []
        for ad in self.l10n_py_associated_document_ids:
            doc_data = {
                "tipoAsociacion": int(ad.association_type),
            }
            if ad.association_type == "1":
                doc_data["cdc"] = ad.cdc
            elif ad.association_type == "2":
                doc_data.update(
                    {
                        "timbrado": ad.timbrado,
                        "establecimiento": ad.establishment,
                        "punto": ad.expedition_point,
                        "numero": ad.doc_number,
                        "tipoDocumentoImpreso": int(ad.doc_type_code),
                        "fecha": (
                            ad.doc_date.strftime("%Y-%m-%d") if ad.doc_date else ""
                        ),
                    }
                )
            elif ad.association_type == "3":
                doc_data.update(
                    {
                        "constanciaTipo": int(ad.constancia_type),
                        "constanciaNumero": ad.constancia_number,
                        "constanciaControl": self.l10n_py_afe_constancia_control or "",
                    }
                )
            docs.append(doc_data)
        return docs

    def _prepare_customer_data(self, partner=None):
        """Preparar datos del cliente (Grupo D receptor).

        ``partner`` permite armar los datos de otro receptor (nominación)."""
        partner = partner or self.partner_id

        # iNatRec: 1=Contribuyente, 2=No Contribuyente
        nat_rec = partner.l10n_py_taxpayer_type or "1"

        # iTiOpe: 1=B2B, 2=B2C, 3=B2G, 4=B2F (extranjero)
        if partner.country_id and partner.country_id.code != "PY":
            ti_ope = "4"  # Extranjero
        elif nat_rec == "2":
            ti_ope = "2"  # B2C
        else:
            ti_ope = "1"  # B2B

        customer_data = {
            "naturalezaReceptor": nat_rec,
            "tipoOperacion": ti_ope,
            "contribuyente": nat_rec == "1",
            "ruc": partner.l10n_py_ruc or "",
            "dvReceptor": partner.l10n_py_ruc_dv or "",
            "tipoContribuyente": "2" if partner.is_company else "1",
            "razonSocial": partner.name,
            "nombreFantasia": partner.l10n_py_fantasy_name or partner.name,
            "direccion": partner.street or "",
            "numeroCasa": (
                partner.street_number if hasattr(partner, "street_number") else "0"
            )
            or "0",
            "pais": self._get_country_alpha3(partner.country_id) or "PRY",
            "paisDescripcion": partner.country_id.name or "Paraguay",
        }

        # Agregar datos de ubicación si están disponibles
        if partner.l10n_py_department_code:
            customer_data.update(
                {
                    "departamento": partner.l10n_py_department_code,
                    "departamentoDescripcion": (
                        partner.state_id.name if partner.state_id else ""
                    ),
                    "ciudad": partner.l10n_py_city_code or "",
                    "ciudadDescripcion": (
                        partner.city_id.l10n_py_set_name or partner.city or ""
                    ),
                }
            )

        # Agregar contacto (Odoo 19 no tiene res.partner.mobile: phone unifica ambos)
        if partner.phone:
            customer_data["telefono"] = partner.phone

        if partner.email:
            customer_data["email"] = partner.email

        # No-contribuyente: incluir documento de identidad (D024/D025)
        if nat_rec == "2":
            if partner.l10n_py_doc_type:
                customer_data["documentoTipo"] = int(partner.l10n_py_doc_type)
            if partner.l10n_py_doc_number:
                customer_data["documentoNumero"] = partner.l10n_py_doc_number

        return customer_data

    def _l10n_py_prepare_afe_receiver_data(self):
        """Receptor de la autofactura: la empresa emisora, como contribuyente."""
        company = self.company_id
        data = self._prepare_customer_data(company.partner_id)
        data.update(
            {
                "naturalezaReceptor": "1",
                "tipoOperacion": "2",
                "contribuyente": True,
                "ruc": company.l10n_py_ruc or "",
                "dvReceptor": company.l10n_py_dv or "",
            }
        )
        data.pop("documentoTipo", None)
        data.pop("documentoNumero", None)
        return data

    def _l10n_py_city_name(self, code, name=False):
        """Nombre de una ciudad: el cargado a mano o el de su código."""
        if name or not code:
            return name or ""
        city = self.env["res.city"].search(
            [
                ("country_id.code", "=", "PY"),
                ("l10n_py_code", "in", [str(code), str(code).zfill(4)]),
            ],
            limit=1,
        )
        return city.l10n_py_set_name or city.name or ""

    def _prepare_payment_condition(self):
        """Preparar condición de pago"""
        payment_condition = {
            "tipo": (
                2 if self.invoice_payment_term_id else 1
            ),  # 1: Contado, 2: Crédito
        }

        if self.invoice_payment_term_id:
            # Es crédito. Vencimientos e importes salen de los apuntes de plazo
            # que ya calculó Odoo: respetan cuotas desiguales, fin de mes, etc.
            term_lines = self.line_ids.filtered(
                lambda line: line.display_type == "payment_term" and line.date_maturity
            ).sorted("date_maturity")
            invoice_date = self.invoice_date or self.date or fields.Date.today()
            first_due = term_lines[:1].date_maturity or invoice_date
            payment_condition["credito"] = {
                # 1: Plazo (un vencimiento), 2: Cuotas (varios)
                "tipo": 2 if len(term_lines) > 1 else 1,
                "plazo": f"{max((first_due - invoice_date).days, 0)} días",
                "cuotas": len(term_lines),
                "infoCuotas": [
                    {
                        "moneda": self.currency_id.name,
                        # en la moneda de la factura, no en la de la compañía
                        "monto": self._l10n_py_round(abs(line.amount_currency)),
                        "vencimiento": line.date_maturity.strftime("%Y-%m-%d"),
                    }
                    for line in term_lines
                ],
            }
        else:
            # Es contado
            payment_condition["entregas"] = [
                {
                    "tipo": int(self.l10n_py_payment_type or "1"),
                    "monto": str(self.amount_total),
                    "moneda": self.currency_id.name,
                    "cambio": 0,
                }
            ]

        return payment_condition

    def _prepare_invoice_lines(self):
        """Preparar líneas de la factura"""
        items = []

        for line in self.invoice_line_ids.filtered(
            lambda line: line.display_type not in ("line_section", "line_note")
            and line.quantity
        ):
            # Afectación y tasa desde account.tax (E731/E734), importes E7/E8
            amounts = self._l10n_py_line_amounts(line)
            iva_rate = amounts["rate"]
            iva_type = int(amounts["affectation"])
            base_gravada = amounts["base"]
            liquidacion_iva = amounts["iva"]

            item = {
                "codigo": (
                    line.product_id.default_code or f"PROD-{line.product_id.id}"
                    if line.product_id
                    else f"SERV-{line.id}"  # línea libre, sin producto
                ),
                # Odoo antepone "[CÓDIGO] " al nombre de línea y permite saltos
                # de línea; el SET valida un patrón en dDesProSer, así que se
                # quita el prefijo y se colapsan los espacios/saltos.
                "descripcion": re.sub(
                    r"\s+",
                    " ",
                    re.sub(
                        r"^\[[^\]]*\]\s*",
                        "",
                        (line.name or line.product_id.name or ""),
                    ),
                ).strip(),
                "observacion": "",
                "ncm": (
                    line.product_id.l10n_py_ncm_code
                    if hasattr(line.product_id, "l10n_py_ncm_code")
                    else ""
                )
                or "",
                "unidadMedida": int(
                    getattr(line.product_id, "l10n_py_unit_code", 0) or 77
                ),  # 77 = UNI
                "cantidad": line.quantity,
                # E721: precio unitario con impuestos incluidos, cualquiera sea
                # la configuración del impuesto en Odoo
                "precioUnitario": amounts["unit_price"],
                "descuento": amounts["unit_discount"],  # dDescItem (por unidad)
                "totalItem": self._l10n_py_round(amounts["total"]),  # dTotOpeItem
                "porcentajeDescuento": line.discount or 0.0,  # dPorcDesIt
                "cambio": 0,
                "ivaTipo": iva_type,
                "ivaBase": amounts["proportion"],  # dPropIVA
                "iva": iva_rate,
                "baseGravada": self._l10n_py_round(base_gravada),  # dBasGravIVA
                "liquidacionIva": self._l10n_py_round(liquidacion_iva),  # dLiqIVAItem
                "baseExenta": self._l10n_py_round(amounts["exempt_base"]),  # dBasExe
                "lote": "",
                "vencimiento": "",
            }

            items.append(item)

        return items

    def _prepare_transport_data(self):
        """Preparar datos de transporte (Grupo G SIFEN)."""
        t = self.l10n_py_transport_id
        data = {
            "modalidad": int(t.transport_mode),
        }
        if t.transport_type:
            data["tipo"] = int(t.transport_type)
        if t.freight_responsibility:
            data["responsableFlete"] = int(t.freight_responsibility)
        if t.incoterm:
            data["condicionNegociacion"] = t.incoterm
        if t.manifest_number:
            data["numeroManifiesto"] = t.manifest_number
        if t.import_clearance_number:
            data["numeroDespachoImportacion"] = t.import_clearance_number
        if t.transport_start_date:
            data["fechaInicio"] = t.transport_start_date.strftime("%Y-%m-%d")
        if t.transport_end_date:
            data["fechaFin"] = t.transport_end_date.strftime("%Y-%m-%d")

        # Departure point
        if t.departure_address:
            data["salida"] = {
                "direccion": t.departure_address,
                "numeroCasa": t.departure_house or 0,
                "departamento": t.departure_department or 0,
                "distrito": t.departure_district or 0,
                "ciudad": t.departure_city or 0,
                "ciudadDescripcion": self._l10n_py_city_name(
                    t.departure_city, t.departure_city_name
                ),
            }

        # Transporter
        if t.transporter_name:
            data["transportista"] = {
                "naturaleza": t.transporter_nature or "1",
                "nombre": t.transporter_name,
                "ruc": t.transporter_ruc or "",
                "dv": t.transporter_dv or "",
                "documentoTipo": int(t.transporter_doc_type or 0),
                "documentoNumero": t.transporter_doc_number or "",
                "direccion": t.transporter_address or "",
                "choferDocumento": t.driver_doc_number or "",
                "choferNombre": t.driver_name or "",
                "choferDireccion": t.driver_address or "",
            }

        # Vehicles
        if t.vehicle_ids:
            data["vehiculos"] = [
                {
                    "tipo": v.vehicle_type,
                    "marca": v.brand,
                    "tipoIdentificacion": int(v.identification_type or "2"),
                    "numero": v.plate_number,
                }
                for v in t.vehicle_ids
            ]

        # Deliveries
        if t.delivery_ids:
            data["entregas"] = [
                {
                    "direccion": d.address,
                    "numeroCasa": d.house_number or 0,
                    "departamento": d.department,
                    "distrito": d.district or 0,
                    "ciudad": d.city,
                    "ciudadDescripcion": self._l10n_py_city_name(d.city, d.city_name),
                }
                for d in t.delivery_ids
            ]

        return data

    def _prepare_autofactura_data(self):
        """Preparar datos de Autofactura Electrónica (Grupo E — gCamAE)."""
        return {
            "tipoConstancia": int(self.l10n_py_afe_constancia_type or "1"),
            "numeroConstancia": self.l10n_py_afe_constancia_number or "",
            "numeroControl": self.l10n_py_afe_constancia_control or "",
            "naturalezaVendedor": int(self.l10n_py_afe_vendor_nature or "1"),
            "tipoDocumentoVendedor": int(self.l10n_py_afe_vendor_doc_type or "1"),
            "numeroDocumentoVendedor": self.l10n_py_afe_vendor_doc_number or "",
            "nombreVendedor": self.l10n_py_afe_vendor_name or "",
            "direccionVendedor": self.l10n_py_afe_vendor_address or "",
            "numeroCasaVendedor": self.l10n_py_afe_vendor_house or 0,
            "departamentoVendedor": self.l10n_py_afe_vendor_department or 0,
            "distritoVendedor": self.l10n_py_afe_vendor_district or 0,
            "ciudadVendedor": self.l10n_py_afe_vendor_city or 0,
            "ciudadVendedorDescripcion": self._l10n_py_city_name(
                self.l10n_py_afe_vendor_city, self.l10n_py_afe_vendor_city_name
            ),
            "direccionProvision": self.l10n_py_afe_provision_address or "",
            "departamentoProvision": self.l10n_py_afe_provision_department or 0,
            "distritoProvision": self.l10n_py_afe_provision_district or 0,
            "ciudadProvision": self.l10n_py_afe_provision_city or 0,
            "ciudadProvisionDescripcion": self._l10n_py_city_name(
                self.l10n_py_afe_provision_city, self.l10n_py_afe_provision_city_name
            ),
        }

    def _get_edi_sequence_number(self):
        """Obtener número de secuencia para EDI"""
        if self.l10n_py_invoice_number:
            return str(self.l10n_py_invoice_number).zfill(7)
        if self.name:
            number = "".join(filter(str.isdigit, self.name.split("/")[-1]))
            return number.zfill(7)[-7:]
        return "0000001"

    def _validate_afe_data(self, docs):
        """Validar datos específicos de Autofactura Electrónica (código 4)."""
        errors = []
        if len(docs) != 1:
            errors.append(
                _("Autofactura: debe tener exactamente 1 documento asociado.")
            )
        elif docs[0].association_type != "3":
            errors.append(
                _(
                    "Autofactura: el documento asociado debe "
                    "ser una constancia electrónica."
                )
            )
        required_fields = [
            ("l10n_py_afe_constancia_type", "el tipo de constancia"),
            ("l10n_py_afe_constancia_number", "el número de constancia"),
            ("l10n_py_afe_constancia_control", "el número de control"),
            ("l10n_py_afe_vendor_doc_number", "el número de documento del vendedor"),
            ("l10n_py_afe_vendor_name", "el nombre del vendedor"),
            ("l10n_py_afe_vendor_address", "la dirección del vendedor"),
        ]
        for field_name, desc in required_fields:
            if not getattr(self, field_name):
                errors.append(_("Autofactura: %s es obligatorio.") % desc)
        return errors

    def _validate_edi_document_type(self):
        """Validar requisitos específicos por tipo de DTE.

        Llamado antes del envío EDI. Retorna lista de errores.
        """
        errors = []
        code = (
            self.l10n_latam_document_type_id.code
            if self.l10n_latam_document_type_id
            else ""
        )
        docs = self.l10n_py_associated_document_ids

        # AFE (code=4): exatamente 1 constância + datos vendedor
        if code == "4":
            errors.extend(self._validate_afe_data(docs))

        # NCE (code=5): exatamente 1 doc associado
        elif code == "5":
            if len(docs) != 1:
                errors.append(
                    _(
                        "Nota de Crédito Electrónica: debe tener "
                        "exactamente 1 documento asociado."
                    )
                )

        # NDE (code=6): exatamente 1 doc associado
        elif code == "6":
            if len(docs) != 1:
                errors.append(
                    _(
                        "Nota de Débito Electrónica: debe tener "
                        "exactamente 1 documento asociado."
                    )
                )

        # NRE (code=7): validações NRE
        elif code == "7":
            if not self.l10n_py_nre_motive:
                errors.append(_("Nota de Remisión: el motivo es obligatorio."))
            # Motivo "1" (traslado por venta) sin doc asociado → requer data estimada
            if self.l10n_py_nre_motive == "1" and not docs:
                if not self.l10n_py_nre_estimated_invoice_date:
                    errors.append(
                        _(
                            "NRE traslado por venta sin documento "
                            "asociado: debe indicar fecha estimada "
                            "de facturación."
                        )
                    )
            # Data estimada no puede exceder el mes de emisión
            if self.l10n_py_nre_estimated_invoice_date and self.invoice_date:
                est_date = self.l10n_py_nre_estimated_invoice_date
                inv_date = self.invoice_date
                # La fecha estimada no debe superar el mes siguiente
                if est_date.month > inv_date.month + 1 or (
                    est_date.year > inv_date.year
                    and not (inv_date.month == 12 and est_date.month == 1)
                ):
                    errors.append(
                        _(
                            "La fecha estimada de facturación no puede "
                            "exceder el mes siguiente al de emisión."
                        )
                    )
            # Motivo "7" (entre locales) → RUC receptor = RUC emissor
            if self.l10n_py_nre_motive == "7":
                partner_ruc = self.partner_id.l10n_py_ruc or ""
                company_ruc = self.company_id.l10n_py_ruc or ""
                if partner_ruc != company_ruc:
                    errors.append(
                        _(
                            "Traslado entre locales: el RUC del "
                            "receptor debe coincidir con el del emisor."
                        )
                    )

        return errors

    def _l10n_py_missing(self, record, prefix, required):
        """Un error por cada campo de ``required`` vacío en ``record``."""
        return [
            self.env._("%(prefix)s: falta %(field)s.", prefix=prefix, field=desc)
            for name, desc in required.items()
            if not record[name]
        ]

    def _l10n_py_check_afe_sifen_data(self):
        """Datos que SIFEN exige en la autofactura (gCamAE y constancia)."""
        prefix = _("Autofactura")
        errors = self._l10n_py_missing(
            self,
            prefix,
            {
                "l10n_py_afe_vendor_doc_type": _("el tipo de documento del vendedor"),
                "l10n_py_afe_vendor_department": _("el departamento del vendedor"),
                "l10n_py_afe_vendor_city": _("la ciudad del vendedor"),
                "l10n_py_afe_provision_address": _("la dirección de provisión"),
                "l10n_py_afe_provision_department": _("el departamento de provisión"),
                "l10n_py_afe_provision_city": _("la ciudad de provisión"),
            },
        )
        for code, name in (
            (self.l10n_py_afe_vendor_city, self.l10n_py_afe_vendor_city_name),
            (self.l10n_py_afe_provision_city, self.l10n_py_afe_provision_city_name),
        ):
            errors += self._l10n_py_check_city_name(prefix, code, name)
        numbers = self.l10n_py_associated_document_ids.mapped("constancia_number")
        if any(number and not re.fullmatch(r"\d{11}", number) for number in numbers):
            errors.append(
                _("Autofactura: el número de constancia debe tener 11 dígitos.")
            )
        control = self.l10n_py_afe_constancia_control
        if control and not re.fullmatch(r"[0-9A-Za-z-]{8}", control):
            errors.append(
                _("Autofactura: el número de control debe tener 8 caracteres.")
            )
        return errors

    def _l10n_py_check_city_name(self, prefix, code, name):
        if code and not self._l10n_py_city_name(code, name):
            return [
                _(
                    "%(prefix)s: indique el nombre de la ciudad de código %(code)s.",
                    prefix=prefix,
                    code=code,
                )
            ]
        return []

    def _l10n_py_check_nre_sifen_data(self):
        """Datos que SIFEN exige en la remisión (gCamNRE y gTransp)."""
        prefix = _("Nota de Remisión")
        errors = []
        if not 1 <= self.l10n_py_nre_km <= 99999:
            errors.append(
                _("Nota de Remisión: indique los kilómetros estimados (1 a 99999).")
            )
        if (
            self.l10n_py_nre_motive == "99"
            and len(self.l10n_py_nre_motive_description or "") < 5
        ):
            errors.append(
                _("Nota de Remisión: describa el motivo (al menos 5 caracteres).")
            )
        transport = self.l10n_py_transport_id
        if not transport:
            errors.append(_("Nota de Remisión: faltan los datos de transporte."))
            return errors
        required = {
            "transport_type": _("el tipo de transporte"),
            "freight_responsibility": _("el responsable del flete"),
            "transport_start_date": _("la fecha de inicio del traslado"),
            "transport_end_date": _("la fecha de fin del traslado"),
            "departure_address": _("la dirección de salida"),
            "departure_department": _("el departamento de salida"),
            "departure_city": _("la ciudad de salida"),
            "delivery_ids": _("el punto de entrega"),
            "vehicle_ids": _("el vehículo"),
            "transporter_nature": _("la naturaleza del transportista"),
            "transporter_name": _("el nombre del transportista"),
            "transporter_address": _("el domicilio fiscal del transportista"),
            "driver_doc_number": _("el documento del chofer"),
            "driver_name": _("el nombre del chofer"),
            "driver_address": _("la dirección del chofer"),
        }
        if transport.transporter_nature == "2":
            required["transporter_doc_type"] = _(
                "el tipo de documento del transportista"
            )
            required["transporter_doc_number"] = _(
                "el número de documento del transportista"
            )
        else:
            required["transporter_ruc"] = _("el RUC del transportista")
            required["transporter_dv"] = _("el DV del transportista")
        errors += self._l10n_py_missing(transport, prefix, required)
        errors += self._l10n_py_check_city_name(
            prefix, transport.departure_city, transport.departure_city_name
        )
        for delivery in transport.delivery_ids:
            errors += self._l10n_py_check_city_name(
                prefix, delivery.city, delivery.city_name
            )
        for vehicle in transport.vehicle_ids:
            if not 4 <= len(vehicle.vehicle_type) <= 10 or len(vehicle.brand) > 10:
                errors.append(
                    _(
                        "Nota de Remisión: el tipo de vehículo lleva de 4 a 10 "
                        "caracteres y la marca hasta 10."
                    )
                )
            size = 20 if vehicle.identification_type == "1" else 7
            if len(re.sub(r"[\s-]", "", vehicle.plate_number)) > size:
                errors.append(
                    _(
                        "Nota de Remisión: la identificación del vehículo %(number)s "
                        "supera los %(size)s caracteres.",
                        number=vehicle.plate_number,
                        size=size,
                    )
                )
        return errors

    def _l10n_py_check_sifen_data(self):
        """Datos obligatorios en SIFEN según el tipo de documento y la moneda."""
        errors = []
        company_partner = self.company_id.partner_id
        if not company_partner.city_id:
            errors.append(_("Seleccione la ciudad en la dirección de la empresa"))
        for city in (company_partner | self.partner_id).city_id:
            if city.country_id.code == "PY" and not city.l10n_py_code:
                errors.append(
                    _(
                        "La ciudad %s no tiene código SET: cárguelo en la ciudad.",
                        city.name,
                    )
                )
        doc_type_code = self.l10n_latam_document_type_id.code
        if doc_type_code == "4":
            errors.extend(self._l10n_py_check_afe_sifen_data())
        elif doc_type_code == "7":
            errors.extend(self._l10n_py_check_nre_sifen_data())
        if any(
            doc.association_type == "2" and doc.doc_type_code == "5"
            for doc in self.l10n_py_associated_document_ids
        ):
            errors.append(
                _(
                    "SIFEN no admite un comprobante de retención como documento "
                    "impreso asociado."
                )
            )

        if self.currency_id.name != "PYG" and not self._l10n_py_get_exchange_rate():
            errors.append(
                _(
                    "Indique el tipo de cambio a guaraníes: no hay cotización "
                    "cargada para %s."
                )
                % self.currency_id.name
            )
        return errors

    def _l10n_py_check_edi_constraints(self):
        """Lista de errores que impiden emitir el DE (vacía si está todo bien).

        Acumula todos los problemas en lugar de cortar en el primero, para que
        el usuario los corrija de una vez.
        """
        self.ensure_one()
        errors = []

        # Validar datos de la empresa
        company = self.company_id
        if not company.l10n_py_ruc:
            errors.append(_("Configure el RUC de la empresa"))
        if not company.l10n_py_economic_activity_ids:
            errors.append(_("Configure al menos una actividad económica en la empresa"))
        if (
            not self.env["l10n_py.edi.connector"]
            .sudo()
            .search_count([("company_id", "=", company.id)])
        ):
            errors.append(
                _("No hay un conector EDI configurado para la empresa %s")
                % company.name
            )

        # Validar datos del cliente (F15)
        partner = self.partner_id
        if partner.l10n_py_taxpayer_type == "1" and not partner.l10n_py_ruc:
            errors.append(_("El cliente contribuyente debe tener RUC"))
        if (
            partner.l10n_py_taxpayer_type == "2"
            and not partner.l10n_py_doc_number
            and partner.l10n_py_doc_type != _DOC_TYPE_INNOMINADO  # dNumIDRec = 0
        ):
            errors.append(
                _(
                    "El cliente no contribuyente debe tener número "
                    "de documento de identidad"
                )
            )

        # dDirRec (D213): obligatoria en remisión y con receptor del exterior
        is_foreign = partner.country_id and partner.country_id.code != "PY"
        is_nre = self.l10n_latam_document_type_id.code == "7"
        if (is_foreign or is_nre) and not partner.street:
            errors.append(
                _(
                    "La dirección del cliente es obligatoria en notas de remisión "
                    "y para clientes del exterior"
                )
            )

        # Validar datos del diario
        journal = self.journal_id
        if not journal.l10n_py_authorization_id:
            errors.append(_("Configure el timbrado en el diario"))

        if (
            journal.l10n_py_authorization_validity
            and journal.l10n_py_authorization_validity < fields.Date.today()
        ):
            errors.append(_("El timbrado está vencido"))

        # Validar productos
        for line in self.invoice_line_ids.filtered(
            lambda line: line.display_type not in ("line_section", "line_note")
        ):
            # dNCM es opcional en SIFEN: una línea sin producto no lo lleva
            if line.product_id and not line.product_id.l10n_py_ncm_code:
                errors.append(
                    _("El producto %s no tiene código NCM") % line.product_id.name
                )

        # Validar requisitos por tipo de documento (F03-F07)
        errors.extend(self._validate_edi_document_type())
        errors.extend(self._l10n_py_check_sifen_data())

        # Validar nominación obligatoria (> Gs. 7.000.000)
        _NOMINACION_THRESHOLD = 7000000
        if self.l10n_py_amount_total_pyg > _NOMINACION_THRESHOLD:
            if partner.l10n_py_taxpayer_type == "2" and (
                partner.l10n_py_doc_type == _DOC_TYPE_INNOMINADO
                or not partner.l10n_py_doc_number
            ):
                errors.append(
                    _(
                        "Facturas superiores a Gs. 7.000.000 no pueden "
                        "ser innominadas. Debe identificar al receptor."
                    )
                )

        return errors

    def _validate_edi_data(self):
        """Validar datos antes de enviar a EDI: un único UserError con todos
        los errores."""
        errors = self._l10n_py_check_edi_constraints()
        if errors:
            raise UserError("\n".join(errors))
        return True

    # ============== PUBLIC METHODS ==============

    def _get_edi_connector(self):
        """Buscar conector EDI de la empresa."""
        connector = (
            self.env["l10n_py.edi.connector"]
            .sudo()
            .search([("company_id", "=", self.company_id.id)], limit=1)
        )
        if not connector:
            raise UserError(_("No hay un conector EDI configurado para esta empresa"))
        return connector

    def _target_new_tab(self, attachment_id):
        """Open an ir.attachment inline in a new browser tab."""
        if attachment_id:
            return {
                "type": "ir.actions.act_url",
                "url": f"/web/content/{attachment_id.id}/{attachment_id.name}",
                "target": "new",
            }

    def action_preview_xml(self):
        """Generar y mostrar XML sin firmar ni enviar (preview)."""
        self.ensure_one()
        self._validate_edi_data()
        document_data = self._prepare_edi_document_data()
        connector = self._get_edi_connector()
        xml_string = connector.preview_document(document_data)
        if not xml_string:
            raise UserError(
                _("El proveedor '%s' no genera el XML localmente.")
                % connector.provider_type
            )

        import base64 as b64

        xml_b64 = b64.b64encode(xml_string.encode("utf-8"))

        attachment = self.env["ir.attachment"].create(
            {
                "name": f"preview_{self.name or self.id}.xml",
                "datas": xml_b64,
                "mimetype": "text/xml",
                "res_model": self._name,
                "res_id": self.id,
            }
        )
        return self._target_new_tab(attachment)

    def _l10n_py_kude_engine(self):
        """``qweb`` (reporte de este módulo, por defecto) o ``pykude``
        (librería externa que dibuja el KuDE desde el XML firmado)."""
        return self._l10n_py_get_param("l10n_py.kude_engine", "qweb")

    def _l10n_py_render_kude_pykude(self, xml_content=None):
        """Bytes del PDF generado por ``pykude`` desde el XML firmado (o desde
        ``xml_content`` en una previsualización)."""
        import base64

        self.ensure_one()
        try:
            from pykude import auto_kude
            from pykude.kude_fe.config import KudeFeConfig
        except ImportError as e:
            raise UserError(
                _(
                    "El motor de KuDE 'pykude' no está instalado. Instale la "
                    "librería o use el motor 'qweb' (parámetro l10n_py.kude_engine)."
                )
            ) from e
        if not xml_content:
            if not self.l10n_py_edi_xml:
                raise UserError(_("No hay XML disponible para generar el KuDE"))
            xml_content = base64.b64decode(self.l10n_py_edi_xml).decode("utf-8")
        config = KudeFeConfig()
        if self.company_id.logo:
            config.logo = base64.b64decode(self.company_id.logo)
        return auto_kude(xml=xml_content, config=config).output()

    def _l10n_py_render_kude_qweb(self):
        """Bytes del PDF del reporte QWeb ``action_kude_report`` (en modo test
        Odoo devuelve el HTML)."""
        self.ensure_one()
        content, _type = self.env["ir.actions.report"]._render_qweb_pdf(
            "l10n_py_edi_base.action_kude_report", res_ids=self.ids
        )
        return content

    def _l10n_py_render_kude(self):
        if self._l10n_py_kude_engine() == "pykude":
            return self._l10n_py_render_kude_pykude()
        return self._l10n_py_render_kude_qweb()

    def action_preview_kude(self):
        """KuDE de previsualización: el reporte QWeb directo, o el PDF de
        pykude a partir del XML preview."""
        import base64

        self.ensure_one()
        if self._l10n_py_kude_engine() != "pykude":
            return (
                self.env.ref("l10n_py_edi_base.action_kude_report")
                .with_context(discard_logo_check=True)
                .report_action(self, config=False)
            )
        xml_content = None
        if not self.l10n_py_edi_xml:
            self._validate_edi_data()
            xml_content = self._get_edi_connector().preview_document(
                self._prepare_edi_document_data()
            )
        pdf_bytes = self._l10n_py_render_kude_pykude(xml_content)

        attachment = self.env["ir.attachment"].create(
            {
                "name": f"KUDE_preview_{self.name or self.id}.pdf",
                "datas": base64.b64encode(pdf_bytes),
                "mimetype": "application/pdf",
                "res_model": self._name,
                "res_id": self.id,
            }
        )
        return self._target_new_tab(attachment)

    # ============== ENVÍO Y PROCESAMIENTO DE RESULTADOS ==============

    def action_send_edi(self):
        """Botón: enviar a SIFEN los documentos seleccionados."""
        moves = self.filtered(
            lambda m: m.l10n_py_edi_status in ("draft", "to_send", "error", "rejected")
        )
        if not moves:
            raise UserError(_("No hay documentos pendientes de envío."))
        moves._l10n_py_edi_send(raise_on_error=len(moves) == 1)

    SENDABLE_STATUSES = ("draft", "to_send", "error", "rejected")

    def _l10n_py_edi_send(self, raise_on_error=False):
        """Envía uno o más DE a través del conector de cada compañía.

        - Solo transmite documentos confirmados y todavía no transmitidos.
        - Valida cada documento (todos los errores juntos).
        - Usa ``send_documents`` (lote) cuando el proveedor lo soporta.
        - El resultado de cada documento se aplica y se confirma (commit) en
          cuanto llega: un fallo posterior no revierte lo que el proveedor ya
          aceptó, y una excepción en un documento no afecta a los demás.
        - Nunca deja un documento en ``sent`` sin resultado.

        :return: dict ``{move: result}`` con los resultados normalizados
            (``None`` para los documentos que no se transmitieron).
        """
        results = {}
        Connector = self.env["l10n_py.edi.connector"]
        for company, company_moves in self.grouped("company_id").items():
            connector = Connector.sudo().search(
                [("company_id", "=", company.id)], limit=1
            )
            valid_moves = self.env["account.move"]
            payloads = []
            for move in company_moves:
                results[move] = None
                if move.l10n_py_edi_status not in self.SENDABLE_STATUSES:
                    continue
                if move.state != "posted":
                    if raise_on_error:
                        raise UserError(
                            _("Confirme %s antes de enviarlo a SIFEN.")
                            % move.display_name
                        )
                    continue
                errors, payload = move._l10n_py_prepare_send_payload()
                if errors:
                    move._l10n_py_edi_apply_result(
                        Connector._make_result(
                            "error",
                            errors=[("", e, "provider") for e in errors],
                            retryable=False,
                        )
                    )
                    if raise_on_error:
                        self._l10n_py_commit_if_possible()
                        raise UserError("\n".join(errors))
                    continue
                payloads.append(payload)
                valid_moves |= move
            if not valid_moves:
                continue
            valid_moves.write(
                {
                    "l10n_py_edi_status": "sent",
                    "l10n_py_edi_errors": False,
                    # el lote de un envío anterior no dice nada de este
                    "l10n_py_edi_batch_id": False,
                }
            )
            if len(valid_moves) > 1 and connector.supports("batch"):
                raw_results = self._l10n_py_call_connector(
                    connector,
                    lambda connector=connector, payloads=payloads: (
                        connector.send_documents(payloads)
                    ),
                    len(payloads),
                )
                for move, raw in zip(valid_moves, raw_results, strict=True):
                    results[move] = move._l10n_py_edi_apply_send_result(connector, raw)
            else:
                for move, payload in zip(valid_moves, payloads, strict=True):
                    raw = self._l10n_py_call_connector(
                        connector,
                        lambda connector=connector, payload=payload: [
                            connector.send_document(payload)
                        ],
                        1,
                    )[0]
                    results[move] = move._l10n_py_edi_apply_send_result(connector, raw)
            if raise_on_error:
                for move in valid_moves:
                    result = results[move]
                    if result["status"] in ("rejected", "error"):
                        raise UserError(
                            _("SIFEN/%(provider)s rechazó el documento:\n%(errors)s")
                            % {
                                "provider": connector.provider_type,
                                "errors": move.l10n_py_edi_errors
                                or result.get("error"),
                            }
                        )
        return results

    def _l10n_py_prepare_send_payload(self):
        """``(errores, datos)`` del envío de este documento."""
        self.ensure_one()
        try:
            if self.l10n_py_edi_deferred:
                return [], self._l10n_py_deferred_payload()
            errors = self._l10n_py_check_edi_constraints()
            return errors, None if errors else self._prepare_edi_document_data()
        except UserError as e:
            return [str(e)], None

    @api.model
    def _l10n_py_call_connector(self, connector, func, count):
        """Llama al conector y garantiza ``count`` resultados: una excepción se
        convierte en un error **incierto** (pudo haberse transmitido), que no
        dispara la contingencia automática."""
        try:
            raw_results = list(func())
            if len(raw_results) != count:
                raise ValueError(
                    f"El conector devolvió {len(raw_results)} resultados para "
                    f"{count} documentos"
                )
            return raw_results
        except Exception as e:  # noqa: BLE001 - cualquier fallo del conector
            _logger.exception("Error enviando DE a %s", connector.provider_type)
            results = []
            for _i in range(count):
                err = connector._error_result(
                    str(e), code="", source="provider", retryable=False
                )
                err["uncertain"] = True
                results.append(err)
            return results

    def _l10n_py_edi_apply_send_result(self, connector, raw):
        """Aplica el resultado de un envío y lo confirma de inmediato."""
        self.ensure_one()
        result = self._l10n_py_normalize_result(raw)
        try:
            with self.env.cr.savepoint():
                self._l10n_py_edi_apply_result(result)
        except Exception as e:  # noqa: BLE001 - el proveedor ya respondió
            _logger.exception(
                "No se pudo registrar el resultado EDI de %s", self.display_name
            )
            doc = (result["result"].get("deList") or [{}])[0]
            vals = {
                "l10n_py_edi_status": result["status"],
                "l10n_py_edi_message": _(
                    "El proveedor respondió pero no se pudo registrar el "
                    "resultado completo: %s"
                )
                % e,
                "l10n_py_edi_errors": self._l10n_py_format_errors(result.get("errors"))
                or str(e),
            }
            for key, field in (
                ("cdc", "l10n_py_cdc"),
                ("protocol", "l10n_py_edi_protocol"),
            ):
                if doc.get(key):
                    vals[field] = doc[key]
            if result["status"] in ("accepted", "accepted_obs"):
                vals["l10n_py_edi_approval_date"] = fields.Datetime.now()
            self.write(vals)
        self._l10n_py_maybe_auto_contingency(connector, result)
        self._l10n_py_commit_if_possible()
        return result

    def _l10n_py_external_number_vals(self, number):
        """Proveedores que asignan la numeración (Sifende): alinea el número
        del documento con el que quedó en el CDC. Devuelve vals para write.

        Si otro documento todavía no transmitido tiene ese número, se
        intercambian (el otro toma el que deja este). Si el otro ya fue
        transmitido no se puede renumerar: se conserva el número de Odoo y se
        deja constancia en el chatter.
        """
        self.ensure_one()
        digits = "".join(filter(str.isdigit, str(number)))[-7:]
        if not digits:
            return {}
        new_number = int(digits)
        old_number = self.l10n_py_invoice_number or 0
        if new_number == old_number:
            return {}
        new_str, old_str = digits.zfill(7), str(old_number).zfill(7)
        other = self.search(
            [
                ("l10n_py_authorization_id", "=", self.l10n_py_authorization_id.id),
                ("l10n_py_invoice_number", "=", new_number),
                ("id", "!=", self.id),
            ],
            limit=1,
        )
        if other and other.l10n_py_edi_status not in self.SENDABLE_STATUSES:
            self.message_post(
                body=_(
                    "El proveedor emitió este documento con el número %(new)s, "
                    "que en Odoo pertenece a %(other)s (ya transmitido). Se "
                    "conserva el número %(old)s: revise la numeración."
                )
                % {"new": new_str, "other": other.display_name, "old": old_str}
            )
            return {}
        if other:
            # liberar el número (NULL no viola la unicidad) y dárselo a este
            self.env.cr.execute(
                "UPDATE account_move SET l10n_py_invoice_number = NULL WHERE id = %s",
                (other.id,),
            )
            other.invalidate_recordset(["l10n_py_invoice_number"])
            # el nombre también es único: se libera antes de dárselo a este
            other_name = other.name
            other.write({"name": f"{other_name} ~"})
            self.env.flush_all()
        vals = {"l10n_py_invoice_number": new_number}
        if self.name and old_number and old_str in self.name:
            vals["name"] = self.name.replace(old_str, new_str)
        self.message_post(
            body=_(
                "Numeración asignada por el proveedor: %(new)s (Odoo tenía %(old)s)."
            )
            % {"new": new_str, "old": old_str}
        )
        if other:
            self.write(vals)
            self.env.flush_all()
            other_vals = {"l10n_py_invoice_number": old_number, "name": other_name}
            if other_name and new_str in other_name and old_number:
                other_vals["name"] = other_name.replace(new_str, old_str)
            other.write(other_vals)
            other.message_post(
                body=_(
                    "Renumerado a %(old)s: el proveedor asignó el número %(new)s "
                    "a %(move)s."
                )
                % {"old": old_str, "new": new_str, "move": self.display_name}
            )
            return {}
        return vals

    @api.model
    def _l10n_py_commit_if_possible(self):
        """Commit fuera de los tests (mismo criterio que
        ``account.move.send._can_commit``)."""
        from odoo import modules, tools

        if not tools.config["test_enable"] and not modules.module.current_test:
            # el rechazo debe persistir aunque el usuario vea un UserError
            self.env.cr.commit()  # pylint: disable=invalid-commit

    @api.model
    def _l10n_py_normalize_result(self, raw):
        """Completa un resultado de conector al contrato normalizado.

        Acepta el formato legado ``{"success", "result", "error"}`` y deriva
        ``status``: éxito con documentos → ``accepted``; éxito solo con
        ``loteId`` → ``processing``; fracaso → ``rejected`` (o ``error`` si
        el conector lo marca reintentable).
        """
        if not isinstance(raw, dict):
            return self.env["l10n_py.edi.connector"]._make_result(
                "error", errors=[("", _("Respuesta inválida del conector"), "provider")]
            )
        if raw.get("status") in (
            "accepted",
            "accepted_obs",
            "processing",
            "rejected",
            "error",
        ):
            raw.setdefault("errors", [])
            raw.setdefault("result", {})
            raw["result"].setdefault("deList", [])
            raw["result"].setdefault("loteId", None)
            raw.setdefault("retryable", raw["status"] == "error")
            raw.setdefault("raw", None)
            raw.setdefault("error", None)
            raw.setdefault(
                "success", raw["status"] in ("accepted", "accepted_obs", "processing")
            )
            return raw
        result = raw.get("result") or {}
        de_list = result.get("deList") or []
        if raw.get("success") and de_list:
            status = "accepted"
        elif raw.get("success") and result.get("loteId"):
            status = "processing"
        elif raw.get("retryable"):
            status = "error"
        else:
            status = "rejected"
        errors = []
        if raw.get("error"):
            errors.append(("", raw["error"], "provider"))
        return self.env["l10n_py.edi.connector"]._make_result(
            status,
            documents=de_list,
            batch_id=result.get("loteId"),
            errors=errors,
            raw=raw.get("raw", raw),
            retryable=bool(raw.get("retryable")),
        )

    @api.model
    def _l10n_py_format_errors(self, errors):
        lines = []
        for err in errors or []:
            code = err.get("code") or ""
            src = "SIFEN" if err.get("source") == "sifen" else _("Proveedor")
            text = err.get("message") or ""
            lines.append(f"[{src}] {code + ': ' if code else ''}{text}")
        return "\n".join(lines)

    def _l10n_py_edi_apply_result(self, result):
        """Aplica un resultado normalizado al documento (estado, CDC, XML, QR...).

        Es el único punto que muta el estado EDI a partir de una respuesta,
        tanto en el envío síncrono como en el polling del cron.
        """
        self.ensure_one()
        status = result["status"]
        docs = result["result"].get("deList") or []
        de_data = docs[0] if docs else {}
        vals = {
            "l10n_py_edi_errors": self._l10n_py_format_errors(result.get("errors")),
            "l10n_py_edi_retryable": bool(result.get("retryable")),
        }
        if result["result"].get("loteId"):
            vals["l10n_py_edi_batch_id"] = result["result"]["loteId"]
        if de_data.get("cdc"):
            vals["l10n_py_cdc"] = de_data["cdc"]
        if de_data.get("code"):
            vals["l10n_py_edi_response_code"] = str(de_data["code"])
        if de_data.get("number"):
            vals.update(self._l10n_py_external_number_vals(de_data["number"]))

        if status in ("accepted", "accepted_obs", "rejected"):
            # rechazado: hay que corregir y volver a firmar
            vals["l10n_py_edi_deferred"] = False
        if status in ("accepted", "accepted_obs"):
            vals.update(
                {
                    "l10n_py_edi_status": status,
                    "l10n_py_edi_protocol": de_data.get("protocol")
                    or self.l10n_py_edi_protocol,
                    "l10n_py_edi_digest": de_data.get("digest")
                    or self.l10n_py_edi_digest,
                    "l10n_py_edi_approval_date": self._l10n_py_parse_datetime(
                        de_data.get("approval_date")
                    )
                    or fields.Datetime.now(),
                    "l10n_py_edi_message": de_data.get("message")
                    or (
                        _("Documento aceptado con observaciones")
                        if status == "accepted_obs"
                        else _("Documento aceptado exitosamente")
                    ),
                }
            )
            if de_data.get("qr"):
                vals["l10n_py_qr_string"] = de_data["qr"]
            if de_data.get("xml"):
                vals.update(
                    self._l10n_py_prepare_xml_vals(
                        de_data["xml"], cdc=vals.get("l10n_py_cdc")
                    )
                )
            self.write(vals)
            self._l10n_py_generate_qr_image()
            self._l10n_py_store_kude(de_data.get("pdf"))
            self.invalidate_recordset(
                ["l10n_py_edi_xml_attachment_id", "l10n_py_kude_attachment_id"]
            )
            self._l10n_py_sync_attachment_names()
        elif status == "processing":
            vals.update(
                {
                    "l10n_py_edi_status": "processing",
                    "l10n_py_edi_message": de_data.get("message")
                    or _("Enviado; esperando respuesta de SIFEN"),
                }
            )
            # Conectores directos: el XML firmado y el QR ya son definitivos
            # aunque SIFEN todavía no haya respondido.
            if de_data.get("qr"):
                vals["l10n_py_qr_string"] = de_data["qr"]
            if de_data.get("xml"):
                vals.update(
                    self._l10n_py_prepare_xml_vals(
                        de_data["xml"], cdc=vals.get("l10n_py_cdc")
                    )
                )
            self.write(vals)
            if de_data.get("qr"):
                self._l10n_py_generate_qr_image()
                self.invalidate_recordset(["l10n_py_edi_xml_attachment_id"])
                self._l10n_py_sync_attachment_names()
        elif status == "rejected":
            vals.update(
                {
                    "l10n_py_edi_status": "rejected",
                    "l10n_py_edi_message": de_data.get("message")
                    or result.get("error")
                    or _("Documento rechazado"),
                }
            )
            self.write(vals)
        else:  # error
            vals.update(
                {
                    "l10n_py_edi_status": "error",
                    "l10n_py_edi_message": result.get("error")
                    or _("Error de transporte"),
                }
            )
            self.write(vals)

    @api.model
    def _l10n_py_parse_datetime(self, value):
        """Convierte la fecha del proveedor (ISO 8601, con o sin zona) a Datetime."""
        if not value:
            return False
        if isinstance(value, datetime):
            dt = value
        else:
            try:
                dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            except ValueError:
                return False
        if dt.tzinfo is None:
            # SIFEN informa dFecProc sin zona, en hora oficial de Paraguay
            # (UTC-3 fijo desde octubre de 2024)
            dt = dt.replace(tzinfo=timezone(timedelta(hours=-3)))
        return dt.astimezone(timezone.utc).replace(tzinfo=None)

    def _l10n_py_prepare_xml_vals(self, xml, cdc=None):
        """Valores para persistir el XML firmado devuelto por el proveedor."""
        import base64 as b64

        if isinstance(xml, str):
            xml = xml.encode("utf-8")
        return {
            "l10n_py_edi_xml": b64.b64encode(xml),
            "l10n_py_edi_xml_filename": f"{cdc or self.l10n_py_cdc or self.name}.xml",
        }

    def _l10n_py_store_kude(self, pdf_bytes):
        """Guarda el KuDE que devuelve el proveedor; si no lo hay, intenta
        generarlo localmente (nunca bloquea la aceptación)."""
        import base64 as b64

        self.ensure_one()
        if pdf_bytes:
            self.write(
                {
                    "l10n_py_kude_pdf": b64.b64encode(pdf_bytes),
                    "l10n_py_kude_filename": f"KUDE_{self.l10n_py_cdc}.pdf",
                }
            )
            return
        try:
            self._generate_kude()
        except Exception as e:
            _logger.warning("Error generando KuDE de %s: %s", self.display_name, e)

    def _process_edi_response(self, response):
        """Compatibilidad: procesar una respuesta cruda del conector."""
        self.ensure_one()
        self._l10n_py_edi_apply_result(self._l10n_py_normalize_result(response))

    def action_check_edi_status(self):
        """Botón/cron: consultar el estado de documentos enviados o en proceso."""
        for move in self.filtered(
            lambda m: m.l10n_py_edi_status in ("sent", "processing", "to_cancel")
        ):
            connector = move._get_edi_connector()
            ref = move.l10n_py_edi_batch_id or move.l10n_py_cdc
            if move.l10n_py_edi_status == "to_cancel":
                # la cancelación es del documento: el lote en el que viajó
                # no dice nada sobre el evento
                ref = move.l10n_py_cdc
            if not ref:
                continue
            result = move._l10n_py_query_status(connector, ref)
            if (
                result is not None
                and result.get("not_found")
                and move.l10n_py_cdc
                and ref != move.l10n_py_cdc
            ):
                # El lote ya no existe en el proveedor: antes de decidir se
                # pregunta por el documento (pudo haberse aprobado igual).
                result = move._l10n_py_query_status(connector, move.l10n_py_cdc)
            if (
                result is not None
                and result.get("not_found")
                and move.l10n_py_edi_status in ("sent", "processing")
            ):
                # SIFEN confirma que nunca recibió el documento (el envío se
                # cortó antes de llegar): vuelve a quedar para reenviar.
                move._l10n_py_edi_apply_result(
                    dict(result, status="error", retryable=True)
                )
                continue
            if result is None or result["status"] == "error":
                # La consulta falló o no trae este documento: sigue pendiente
                # y se volverá a consultar. Nunca se pasa a "error" un DE ya
                # transmitido por un problema al preguntar por él.
                _logger.info(
                    "Consulta de estado sin resultado para %s: %s",
                    move.display_name,
                    result and result.get("error"),
                )
                continue
            if move.l10n_py_edi_status == "to_cancel":
                move._l10n_py_edi_apply_cancel_poll(result)
            elif result["status"] != "processing" or result["result"].get("deList"):
                move._l10n_py_edi_apply_result(result)
                docs = result["result"].get("deList") or []
                if (
                    move.l10n_py_edi_status in ("accepted", "accepted_obs")
                    and docs
                    and docs[0].get("cancelled")
                ):
                    # aprobado y luego cancelado por fuera de Odoo (consola
                    # del proveedor): se refleja la cancelación
                    move._l10n_py_edi_apply_cancel_result(
                        self.env["l10n_py.edi.connector"]._make_result(
                            "accepted", documents=docs[:1]
                        )
                    )

    def _l10n_py_query_status(self, connector, ref):
        """Consulta ``ref`` (lote o CDC) y devuelve el resultado de este
        asiento, o ``None`` si la consulta falló o no lo incluye."""
        self.ensure_one()
        cache = self.env.context.get("l10n_py_status_cache")
        key = (connector.id, ref)
        if cache is not None and key in cache:
            raw = cache[key]
        else:
            try:
                raw = connector.check_status(ref)
            except Exception as e:
                _logger.warning(
                    "Error consultando estado de %s: %s", self.display_name, e
                )
                return None
            if cache is not None:
                cache[key] = raw
        return self._l10n_py_select_document_result(self._l10n_py_normalize_result(raw))

    def _l10n_py_select_document_result(self, result):
        """Reduce el resultado de un lote al documento de este asiento.

        Los conectores con lote devuelven en ``deList`` un elemento por DE,
        cada uno con su propio ``status``; se conserva solo el que coincide
        con el CDC del asiento y su estado pasa a ser el del resultado. Si el
        lote trae varios documentos y ninguno es el de este asiento devuelve
        ``None``: nunca se aplica el resultado de otro documento.
        """
        self.ensure_one()
        docs = result.get("result", {}).get("deList") or []
        if len(docs) <= 1:
            return result
        match = [
            d for d in docs if self.l10n_py_cdc and d.get("cdc") == self.l10n_py_cdc
        ]
        if not match:
            return None
        doc = match[0]
        status = doc.get("status") or result["status"]
        errors = [
            e
            for e in result.get("errors") or []
            if not e.get("message", "").startswith("[")
            or e["message"].startswith(f"[{self.l10n_py_cdc}]")
        ]
        selected = dict(result, status=status, errors=errors)
        selected["result"] = dict(result["result"], deList=[doc])
        selected["success"] = status in ("accepted", "accepted_obs", "processing")
        selected["error"] = (
            "; ".join(
                f"{e['code']}: {e['message']}" if e.get("code") else e["message"]
                for e in errors
            )
            or None
        )
        return selected

    def _l10n_py_generate_qr_image(self):
        """Genera la imagen PNG del QR (l10n_py_qr_code) desde el enlace."""
        from ..services.qr_generator import QRGenerator

        for move in self:
            if move.l10n_py_qr_string:
                move.l10n_py_qr_code = QRGenerator.generate_image(
                    move.l10n_py_qr_string
                )

    def action_l10n_py_preview_qr(self):
        """Genera CDC + QR (firma local) SIN transmitir, para previsualizar.

        Útil para verificar el QR/KuDE en pruebas. El CDC generado es de
        previsualización; la emisión real lo regenera al transmitir.
        """
        self.ensure_one()
        self._validate_edi_data()
        document_data = self._prepare_edi_document_data()
        connector = self._get_edi_connector()
        result = connector.preview_qr(document_data)
        if not result or not result.get("qr"):
            raise UserError(
                _(
                    "No se pudo generar el QR. Verifique el certificado y el "
                    "CSC/IdCSC configurados en el conector EDI."
                )
            )
        self.write(
            {
                "l10n_py_cdc": result.get("cdc"),
                "l10n_py_qr_string": result["qr"],
            }
        )
        self._l10n_py_generate_qr_image()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "title": _("QR generado"),
                "message": _("CDC y código QR de previsualización generados."),
                "sticky": False,
            },
        }

    # Plazos de cancelación por tipo de DE (MT v150 §6.2.1), en horas desde
    # la aprobación de SIFEN.
    CANCEL_LIMIT_HOURS = {"1": 48, "4": 48, "5": 168, "6": 168, "7": 168}

    def _l10n_py_cancel_deadline(self):
        """Fecha/hora límite para el evento de cancelación, o False."""
        self.ensure_one()
        if not self.l10n_py_edi_approval_date:
            return False
        code = self.l10n_latam_document_type_id.code or "1"
        hours = self.CANCEL_LIMIT_HOURS.get(code, 48)
        return self.l10n_py_edi_approval_date + relativedelta(hours=hours)

    def _validate_cancel_deadline(self):
        """Levanta UserError si el plazo de cancelación expiró."""
        self.ensure_one()
        deadline = self._l10n_py_cancel_deadline()
        if deadline and fields.Datetime.now() > deadline:
            raise UserError(
                _(
                    "El plazo de cancelación expiró el %(deadline)s "
                    "(%(hours)s horas desde la aprobación).",
                    deadline=fields.Datetime.to_string(deadline),
                    hours=self.CANCEL_LIMIT_HOURS.get(
                        self.l10n_latam_document_type_id.code or "1", 48
                    ),
                )
            )

    def action_cancel_edi(self, reason=""):
        """Evento de cancelación del DE aprobado."""
        self.ensure_one()
        if not self.l10n_py_cdc:
            raise UserError(_("No se puede cancelar un documento sin CDC"))
        if self.l10n_py_edi_status not in ("accepted", "accepted_obs"):
            raise UserError(
                _("Solo se pueden cancelar documentos aprobados por SIFEN.")
            )
        self._validate_cancel_deadline()
        self._get_edi_connector()
        event = self.env["l10n_py.edi.event"].create(
            {
                "move_id": self.id,
                "company_id": self.company_id.id,
                "cdc": self.l10n_py_cdc,
                "event_type": "cancel",
                "reason": reason or _("Cancelación"),
            }
        )
        event.action_send()
        if event.state in ("rejected", "error"):
            raise UserError(
                _("Error cancelando documento:\n%s")
                % (event.errors or event.response_message)
            )
        return event

    def _l10n_py_edi_apply_cancel_poll(self, result):
        """Resuelve una cancelación en proceso a partir de la consulta del DE.

        La consulta devuelve el estado del **documento**, no el del evento:
        solo se da por cancelado si el conector informa explícitamente que el
        DE está cancelado (``cancelled`` en el documento o en el resultado).
        Si el DE sigue aprobado la cancelación continúa pendiente; pasado un
        día del plazo legal se da por no confirmada y el documento vuelve a
        aprobado.
        """
        self.ensure_one()
        docs = result["result"].get("deList") or []
        doc = docs[0] if docs else {}
        Connector = self.env["l10n_py.edi.connector"]
        if doc.get("cancelled") or result.get("cancelled"):
            self._l10n_py_edi_apply_cancel_result(
                Connector._make_result("accepted", documents=[doc])
            )
            return
        if result["status"] not in ("accepted", "accepted_obs"):
            return
        deadline = self._l10n_py_cancel_deadline()
        if deadline and fields.Datetime.now() > deadline + relativedelta(hours=24):
            self._l10n_py_edi_apply_cancel_result(
                Connector._make_result(
                    "rejected",
                    errors=[
                        (
                            "",
                            _(
                                "SIFEN no confirmó la cancelación dentro del plazo: "
                                "el documento sigue aprobado."
                            ),
                            "provider",
                        )
                    ],
                )
            )

    def _l10n_py_on_event_result(self, event, result):
        """Aplica al documento el resultado de un evento (``l10n_py.edi.event``)."""
        self.ensure_one()
        if event.event_type == "cancel":
            self._l10n_py_edi_apply_cancel_result(result)
            return
        if event.state != "accepted":
            return
        if event.event_type == "nomination":
            self.message_post(
                body=_(
                    "Receptor nominado ante SIFEN: %(partner)s "
                    "(protocolo %(protocol)s)."
                )
                % {
                    "partner": event.partner_id.display_name,
                    "protocol": event.protocol or "-",
                }
            )
        else:
            self.message_post(
                body=_(
                    "Evento '%(event)s' aprobado por SIFEN (protocolo %(protocol)s)."
                )
                % {
                    "event": dict(event._fields["event_type"].selection)[
                        event.event_type
                    ],
                    "protocol": event.protocol or "-",
                }
            )

    # ============== CONTINGENCIA ==============

    def _l10n_py_switch_to_contingency(self, motive):
        """Pasa documentos no aprobados a emisión en contingencia (iTipEmi=2):
        el CDC cambia (dígito 34), por eso se regenera al transmitir.

        SIFEN todavía rechaza ese tipo de emisión (código 1050): los conectores
        que firman localmente (``deferred``) dejan el documento firmado como
        emisión normal y lo transmiten después.
        """
        for move in self:
            if move.l10n_py_edi_status not in ("draft", "to_send", "error", "rejected"):
                raise UserError(
                    _("%s ya fue transmitido: no puede pasar a contingencia.")
                    % move.display_name
                )
            connector = move._get_edi_connector()
            if not connector.supports("contingency"):
                move._l10n_py_defer_transmission(connector, motive)
                continue
            move.write(
                {
                    "l10n_py_emission_type": "2",
                    "l10n_py_contingency_motive": motive,
                    "l10n_py_edi_status": "to_send"
                    if move.state == "posted"
                    else "draft",
                    "l10n_py_cdc": False,
                    "l10n_py_qr_string": False,
                    "l10n_py_qr_code": False,
                    "l10n_py_edi_errors": False,
                    "l10n_py_edi_message": _("Emisión en contingencia: %s") % motive,
                }
            )
            move.message_post(body=_("Documento pasado a contingencia: %s") % motive)
        return True

    def _l10n_py_defer_transmission(self, connector, motive):
        """Firma el documento sin transmitirlo: el KuDE se puede entregar y el
        cron transmite ese mismo XML dentro del plazo."""
        self.ensure_one()
        if self.l10n_py_edi_deferred:
            return
        if not connector.supports("deferred"):
            raise UserError(
                _(
                    "El proveedor '%s' no admite la emisión en contingencia ni la "
                    "transmisión diferida."
                )
                % connector.provider_type
            )
        if self.state != "posted":
            raise UserError(
                _("Confirme %s antes de emitirlo en contingencia.") % self.display_name
            )
        self._validate_edi_data()
        document = connector.sign_document(self._prepare_edi_document_data())
        self.write(
            {
                "l10n_py_edi_deferred": True,
                "l10n_py_contingency_motive": motive,
                "l10n_py_edi_status": "to_send",
                "l10n_py_cdc": document["cdc"],
                "l10n_py_qr_string": document.get("qr") or False,
                "l10n_py_edi_errors": False,
                "l10n_py_edi_message": _("Transmisión diferida: %s") % motive,
                **self._l10n_py_prepare_xml_vals(document["xml"], document["cdc"]),
            }
        )
        self._l10n_py_generate_qr_image()
        self._l10n_py_store_kude(None)
        self.invalidate_recordset(
            ["l10n_py_edi_xml_attachment_id", "l10n_py_kude_attachment_id"]
        )
        self._l10n_py_sync_attachment_names()
        self.message_post(
            body=_(
                "Documento firmado con transmisión diferida: %(motive)s. Debe "
                "llegar a SIFEN antes del %(deadline)s."
            )
            % {
                "motive": motive,
                "deadline": self._l10n_py_deferred_deadline_text(),
            }
        )

    def _l10n_py_deferred_deadline_text(self):
        """Plazo de transmisión. El plazo guardado cuenta desde las 0:00 del día
        de emisión, en hora de Paraguay."""
        self.ensure_one()
        deadline = self.l10n_py_transmission_deadline
        return deadline.strftime("%d/%m/%Y %H:%M") if deadline else "-"

    def _l10n_py_deferred_payload(self):
        """Datos de envío de un documento ya firmado: su propio XML."""
        import base64 as b64

        self.ensure_one()
        return {
            "tipoDocumento": int(self.l10n_latam_document_type_id.code or "1"),
            "xmlFirmado": b64.b64decode(self.l10n_py_edi_xml).decode("utf-8"),
        }

    def _l10n_py_maybe_auto_contingency(self, connector, result=None):
        """Tras un error de transporte, pasa a contingencia (o a transmisión
        diferida) si la compañía lo tiene activado y el proveedor lo soporta.

        Nunca cuando el envío es **incierto** (timeout de lectura o excepción
        después de transmitir): SIFEN pudo haber aprobado el documento y la
        contingencia cambia el CDC, lo que emitiría el mismo número dos veces.
        """
        if result is not None and (
            result.get("uncertain")
            or any(
                str(e.get("code") or "").upper().endswith("TIMEOUT")
                for e in result.get("errors") or []
            )
        ):
            return
        for move in self:
            if (
                move.company_id.l10n_py_edi_auto_contingency
                and move.l10n_py_edi_status == "error"
                and move.l10n_py_edi_retryable
                and move.l10n_py_emission_type == "1"
                and not move.l10n_py_edi_deferred
                and (
                    connector.supports("contingency") or connector.supports("deferred")
                )
            ):
                move._l10n_py_switch_to_contingency(
                    _("SIFEN no disponible: %s") % (move.l10n_py_edi_message or "")
                )

    def _l10n_py_edi_apply_cancel_result(self, result, raise_on_error=False):
        self.ensure_one()
        status = result["status"]
        errors = self._l10n_py_format_errors(result.get("errors"))
        if status != "processing":
            # el evento que quedó "enviado" se resuelve junto con el documento
            self.env["l10n_py.edi.event"].sudo().search(
                [
                    ("move_id", "=", self.id),
                    ("event_type", "=", "cancel"),
                    ("state", "=", "sent"),
                ]
            ).write(
                {
                    "state": "accepted"
                    if status in ("accepted", "accepted_obs")
                    else "rejected",
                    "errors": errors or False,
                }
            )
        if status in ("accepted", "accepted_obs"):
            self.write(
                {
                    "l10n_py_edi_status": "cancelled",
                    "l10n_py_edi_message": _("Cancelado el %s")
                    % fields.Datetime.to_string(fields.Datetime.now()),
                    "l10n_py_edi_errors": False,
                }
            )
        elif status == "processing":
            self.write(
                {
                    "l10n_py_edi_status": "to_cancel",
                    "l10n_py_edi_message": _(
                        "Cancelación enviada; esperando respuesta"
                    ),
                }
            )
        else:
            # El evento fue rechazado o falló el transporte: el DE sigue aprobado.
            if self.l10n_py_edi_status == "to_cancel":
                self.l10n_py_edi_status = "accepted"
            self.l10n_py_edi_errors = errors
            if raise_on_error:
                raise UserError(
                    _("Error cancelando documento:\n%s")
                    % (errors or result.get("error"))
                )

    def action_retry_edi(self):
        """Reintentar envío de documento"""
        self.ensure_one()

        if self.l10n_py_edi_status not in ["error", "rejected"]:
            raise UserError(
                _("Solo se pueden reintentar documentos con error o rechazados")
            )

        return self.action_send_edi()

    def action_download_xml(self):
        """Descargar XML del documento"""
        self.ensure_one()

        if not self.l10n_py_edi_xml:
            raise UserError(_("No hay XML disponible para este documento"))

        return {
            "type": "ir.actions.act_url",
            "url": (
                f"/web/content/{self._name}/{self.id}/l10n_py_edi_xml/"
                f"{self.l10n_py_edi_xml_filename}?download=true"
            ),
            "target": "self",
        }

    def action_download_kude(self):
        """Descargar KUDE (PDF)"""
        self.ensure_one()

        if not self.l10n_py_kude_pdf:
            # Intentar generar KUDE
            self._generate_kude()

        if not self.l10n_py_kude_pdf:
            raise UserError(_("No hay KUDE disponible para este documento"))

        return {
            "type": "ir.actions.act_url",
            "url": (
                f"/web/content/{self._name}/{self.id}/l10n_py_kude_pdf/"
                f"{self.l10n_py_kude_filename}?download=true"
            ),
            "target": "self",
        }

    def _generate_kude(self):
        """Generar y guardar el KuDE (representación gráfica del DE) con el
        motor configurado (``l10n_py.kude_engine``)."""
        import base64

        self.ensure_one()
        if self._l10n_py_kude_engine() == "pykude" and not self.l10n_py_edi_xml:
            return
        if not self.l10n_py_cdc:
            return
        pdf_bytes = self._l10n_py_render_kude()
        self.l10n_py_kude_pdf = base64.b64encode(pdf_bytes)
        self.l10n_py_kude_filename = f"KUDE_{self.l10n_py_cdc}.pdf"

    # ============== CRON METHODS ==============

    @api.model
    def _cron_check_edi_status(self, limit=None):
        """Reenvía contingencias y diferidos pendientes y aplica el estado de
        los documentos enviados/en proceso (``check_status`` del conector).

        Prioriza los documentos más cercanos al plazo de transmisión. El
        tamaño de cada corrida se controla con ``l10n_py.cron_batch_size``.
        """
        limit = limit or int(self._l10n_py_get_param("l10n_py.cron_batch_size", 50))
        contingency_docs = self.search(
            [
                "|",
                ("l10n_py_emission_type", "=", "2"),
                ("l10n_py_edi_deferred", "=", True),
                ("state", "=", "posted"),
                "|",
                ("l10n_py_edi_status", "=", "to_send"),
                "&",
                ("l10n_py_edi_status", "=", "error"),
                ("l10n_py_edi_retryable", "=", True),
            ],
            order="l10n_py_transmission_deadline asc",
            limit=limit,
        )
        for doc in contingency_docs:
            try:
                # sin savepoint: el envío aísla cada documento y confirma
                # (commit) su resultado
                doc._l10n_py_edi_send()
            except Exception:
                _logger.exception("Error reenviando contingencia %s", doc.display_name)

        pending_docs = self.search(
            [("l10n_py_edi_status", "in", ["sent", "processing", "to_cancel"])],
            order="l10n_py_transmission_deadline asc",
            limit=limit,
        )
        # los documentos de un mismo lote comparten una sola consulta
        pending_docs = pending_docs.with_context(l10n_py_status_cache={})
        for doc in pending_docs:
            try:
                with self.env.cr.savepoint():
                    doc.action_check_edi_status()
            except Exception:
                _logger.exception(
                    "Error verificando estado EDI de %s", doc.display_name
                )
