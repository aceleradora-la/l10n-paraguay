# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import json
import re

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

# Valores admitidos por la especificación técnica de importación de Tesakã
# (versión 16, 23/12/2020), tabla RETENCION.
TESAKA_CURRENCIES = ("PYG", "USD", "EUR", "BRL")
TESAKA_RENTA_PERCENTAGES = (
    0,
    0.4,
    0.5,
    1,
    1.5,
    2,
    2.4,
    3,
    4.5,
    8,
    10,
    15,
    20,
    30,
)
TESAKA_IVA_PERCENTAGES = {
    "10": (0, 0.90909, 30, 50, 70, 100),
    "5": (0, 0.90909, 10, 30, 50, 70, 100),
}
NUMBER_PATTERN = r"\d{3}-\d{3}-\d{1,7}"


class L10nPyWithholdingCertificate(models.Model):
    _name = "l10n_py.withholding.certificate"
    _description = "Comprobante de retención (Paraguay)"
    _inherit = "mail.thread"
    _order = "date desc, id desc"
    _check_company_auto = True

    state = fields.Selection(
        [
            ("draft", "Por emitir"),
            ("exported", "Exportado"),
            ("issued", "Emitido"),
            ("cancelled", "Anulado"),
        ],
        string="Estado",
        default="draft",
        required=True,
        copy=False,
        tracking=True,
    )
    number = fields.Char(
        string="Número",
        copy=False,
        tracking=True,
        help="Número que asigna la DNIT al emitir el comprobante con Tesakã.",
    )
    control_number = fields.Char(string="Número de control", copy=False)
    date = fields.Date(string="Fecha de retención", required=True)
    company_id = fields.Many2one("res.company", string="Empresa", required=True)
    partner_id = fields.Many2one("res.partner", string="Proveedor", required=True)
    payment_id = fields.Many2one(
        "account.payment", string="Pago", ondelete="set null", check_company=True
    )
    move_id = fields.Many2one(
        "account.move",
        string="Factura",
        required=True,
        ondelete="restrict",
        check_company=True,
    )
    currency_id = fields.Many2one("res.currency", string="Moneda", required=True)
    line_ids = fields.One2many(
        "l10n_py.withholding.certificate.line",
        "certificate_id",
        string="Impuestos retenidos",
    )
    amount_iva = fields.Monetary(
        string="IVA retenido", compute="_compute_amounts", store=True
    )
    amount_renta = fields.Monetary(
        string="Renta retenida", compute="_compute_amounts", store=True
    )
    amount_total = fields.Monetary(
        string="Total retenido", compute="_compute_amounts", store=True
    )

    _number_unique = models.UniqueIndex(
        "(company_id, number) WHERE number IS NOT NULL AND state != 'cancelled'",
        "Ya hay un comprobante de retención con ese número.",
    )

    @api.depends("line_ids.amount", "line_ids.tax_id")
    def _compute_amounts(self):
        for certificate in self:
            iva = certificate.line_ids.filtered(
                lambda line: line.tax_id.l10n_py_withholding_type == "iva"
            )
            certificate.amount_iva = sum(iva.mapped("amount"))
            certificate.amount_total = sum(certificate.line_ids.mapped("amount"))
            certificate.amount_renta = certificate.amount_total - certificate.amount_iva

    @api.depends("number", "move_id")
    def _compute_display_name(self):
        for certificate in self:
            certificate.display_name = certificate.number or self.env._(
                "Retención por emitir (%(invoice)s)",
                invoice=certificate.move_id.ref or certificate.move_id.name,
            )

    @api.constrains("number")
    def _check_number(self):
        for certificate in self:
            if certificate.number and not re.fullmatch(
                NUMBER_PATTERN, certificate.number
            ):
                raise ValidationError(
                    self.env._("El número debe tener el formato 001-001-0000001.")
                )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_issued(self):
        if any(certificate.number for certificate in self):
            raise UserError(
                self.env._(
                    "No se puede eliminar un comprobante de retención ya emitido."
                )
            )

    # ------------------------------------------------------------------
    # Acciones
    # ------------------------------------------------------------------

    def _l10n_py_set_issued(self, number, control_number=False):
        self.ensure_one()
        self.write(
            {
                "number": number,
                "control_number": control_number or self.control_number,
                "state": "issued",
            }
        )

    def action_mark_issued(self):
        for certificate in self:
            if not certificate.number:
                raise UserError(self.env._("Cargue el número asignado por la DNIT."))
            certificate._l10n_py_set_issued(certificate.number)

    def action_mark_cancelled(self):
        """El comprobante ya fue anulado en Tesakã / Marangatú."""
        self.state = "cancelled"

    def action_export_tesaka(self):
        """Genera el archivo que se carga en Tesakã con «Importar comprobantes»."""
        certificates = self.sorted(lambda c: (c.date, c.id))
        if not certificates:
            raise UserError(self.env._("Seleccione al menos un comprobante."))
        if len(certificates.company_id) > 1:
            raise UserError(
                self.env._("Exporte los comprobantes de una sola empresa por archivo.")
            )
        if certificates.filtered(lambda c: c.state in ("issued", "cancelled")):
            raise UserError(
                self.env._("Solo se exportan comprobantes por emitir o ya exportados.")
            )
        data = [certificate._l10n_py_tesaka_data() for certificate in certificates]
        attachment = self.env["ir.attachment"].create(
            {
                "name": "tesaka_{}.json".format(
                    fields.Datetime.context_timestamp(
                        self, fields.Datetime.now()
                    ).strftime("%Y%m%d_%H%M%S")
                ),
                "raw": json.dumps(data, ensure_ascii=False, indent=2).encode(),
                "mimetype": "application/json",
            }
        )
        certificates.state = "exported"
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{attachment.id}?download=true",
            "target": "download",
        }

    # ------------------------------------------------------------------
    # Archivo de Tesakã
    # ------------------------------------------------------------------

    def _l10n_py_paid_ratio(self):
        """Parte de la factura que cubre el pago (incluye el cambio de moneda)."""
        self.ensure_one()
        line = self.line_ids[:1]
        base = self.move_id._l10n_py_withholding_base(line.tax_id)
        return line.base_amount / base if base else 0.0

    def _l10n_py_export_currency(self):
        """``(moneda, factor de conversión, tipo de cambio a guaraníes)``. Las
        monedas que Tesakã no admite se informan en guaraníes."""
        self.ensure_one()
        pyg = self.env.ref("base.PYG")
        if self.currency_id == pyg:
            return pyg, 1.0, 0
        rate = self.currency_id._get_conversion_rate(
            self.currency_id, pyg, self.company_id, self.date
        )
        if rate == 1.0:
            raise UserError(
                self.env._(
                    "%(certificate)s: no hay cotización de %(currency)s al %(date)s.",
                    certificate=self.display_name,
                    currency=self.currency_id.name,
                    date=fields.Date.to_string(self.date),
                )
            )
        if self.currency_id.name in TESAKA_CURRENCIES:
            return self.currency_id, 1.0, round(rate)
        return pyg, rate, 0

    def _l10n_py_get_percentages(self):
        """Porcentajes a informar, uno por tipo de retención."""
        self.ensure_one()
        percentages = {"10": 0, "5": 0, "renta": 0}
        concepts = {"iva": "", "renta": ""}
        for line in self.line_ids:
            tax = line.tax_id
            kind = tax.l10n_py_withholding_type
            key = tax.l10n_py_withholding_iva_rate if kind == "iva" else "renta"
            concept = tax.l10n_py_tesaka_concept
            if not key or not concept:
                raise UserError(
                    self.env._(
                        "Complete los datos de Tesakã en el impuesto %(tax)s.",
                        tax=tax.name,
                    )
                )
            if percentages[key] or concepts[kind] not in ("", concept):
                raise UserError(
                    self.env._(
                        "%(certificate)s: Tesakã admite un solo concepto y "
                        "porcentaje por impuesto en cada comprobante.",
                        certificate=self.display_name,
                    )
                )
            value = float(f"{tax.l10n_py_withholding_percentage:.5f}")
            allowed = TESAKA_IVA_PERCENTAGES.get(key, TESAKA_RENTA_PERCENTAGES)
            if value not in allowed:
                raise UserError(
                    self.env._(
                        "%(certificate)s: la especificación de importación de "
                        "Tesakã no admite el %(percentage)s%%. Cargue este "
                        "comprobante a mano en Tesakã y anote aquí su número.",
                        certificate=self.display_name,
                        percentage=f"{value:g}".replace(".", ","),
                    )
                )
            percentages[key] = int(value) if value.is_integer() else value
            concepts[kind] = concept
        return percentages, concepts

    def _l10n_py_tesaka_informado(self):
        self.ensure_one()
        partner = self.partner_id
        situation = partner._l10n_py_tesaka_situation()
        address = ", ".join(filter(None, (partner.street, partner.city)))
        vals = {
            "situacion": situation,
            "nombre": partner.name,
            "nombreFantasia": partner.l10n_py_fantasy_name or None,
            "ruc": None,
            "dv": None,
            "tipoIdentificacion": None,
            "identificacion": None,
            "domicilio": address,
            "direccion": address,
            "correoElectronico": partner.email or "",
            "telefono": partner.phone or "",
        }
        if situation == "CONTRIBUYENTE":
            vals.update(ruc=partner.l10n_py_ruc, dv=partner.l10n_py_ruc_dv)
            return vals
        if not partner.vat or not partner.email:
            raise UserError(
                self.env._(
                    "Complete el número de identificación y el correo de "
                    "%(partner)s: Tesakã los exige.",
                    partner=partner.display_name,
                )
            )
        identification_types = {
            self.env.ref("l10n_py_base.it_ci"): "CEDULA",
            self.env.ref("l10n_py_base.it_pasaporte"): "PASAPORTE",
            self.env.ref("l10n_py_base.it_carnet_residencia"): "CARNE_RESIDENCIA",
        }
        vals.update(
            tipoIdentificacion=identification_types.get(
                partner.l10n_latam_identification_type_id,
                "IDENTIFICACION_TRIBUTARIA",
            ),
            identificacion=partner.vat,
        )
        if situation == "NO_RESIDENTE":
            vals.update(
                pais=partner.country_id.code,
                tieneRepresentante=False,
                tieneBeneficiario=False,
            )
        return vals

    def _l10n_py_tesaka_transaccion(self):
        self.ensure_one()
        move = self.move_id
        situation = self.partner_id._l10n_py_tesaka_situation()
        is_self_invoice = move.l10n_latam_document_type_id == self.env.ref(
            "l10n_py_account.dc_py_af"
        )
        number = move.l10n_latam_document_number or move.ref or move.name
        timbrado = move.l10n_py_supplier_timbrado
        if situation == "CONTRIBUYENTE" or is_self_invoice:
            if not re.fullmatch(NUMBER_PATTERN, number or "") or not timbrado:
                raise UserError(
                    self.env._(
                        "Factura %(invoice)s: Tesakã exige el timbrado del "
                        "proveedor y el número con formato 001-001-0000001.",
                        invoice=move.display_name,
                    )
                )
        else:
            timbrado = "0"
        terms = move.line_ids.filtered(lambda line: line.display_type == "payment_term")
        # sin término de pago Odoo pone como vencimiento la fecha de carga
        on_credit = move.invoice_payment_term_id and any(
            line.date_maturity > move.invoice_date for line in terms
        )
        vals = {
            "condicionCompra": "CREDITO" if on_credit else "CONTADO",
            "tipoComprobante": 5 if is_self_invoice else 1,
            "numeroComprobanteVenta": number,
            "fecha": fields.Date.to_string(move.invoice_date),
            "numeroTimbrado": timbrado,
        }
        if on_credit:
            vals["cuotas"] = len(terms)
        return vals

    def _l10n_py_tesaka_detalle(self, currency, factor):
        """Una línea por tasa con la parte pagada de la factura, IVA incluido."""
        self.ensure_one()
        move = self.move_id
        ratio = self._l10n_py_paid_ratio() * factor
        descriptions = {10: [], 5: [], 0: []}
        for line in move.invoice_line_ids.filtered(
            lambda line: line.display_type == "product"
        ):
            rate = line.tax_ids._l10n_py_get_iva_params()[0]
            descriptions[rate].append((line.name or "").replace("\n", " "))
        detail = []
        for rate, amount in (
            (10, move.l10n_py_amount_subtotal_10),
            (5, move.l10n_py_amount_subtotal_5),
            (0, move.l10n_py_amount_exempt + move.l10n_py_amount_exonerated),
        ):
            price = currency.round(amount * ratio)
            if price:
                text = "; ".join(filter(None, descriptions[rate])) or _rate_label(rate)
                detail.append(
                    {
                        "cantidad": 1,
                        "tasaAplica": str(rate),
                        "precioUnitario": (
                            int(price) if currency.is_zero(price % 1) else price
                        ),
                        "descripcion": text[:300],
                    }
                )
        return detail

    def _l10n_py_check_tesaka_amounts(self, detail, percentages, currency, factor):
        """Tesakã recalcula los importes: si no coinciden con lo retenido en el
        pago, el comprobante saldría por otro valor."""
        self.ensure_one()
        base_total = iva_total = 0.0
        for item in detail:
            rate = int(item["tasaAplica"])
            iva = item["precioUnitario"] * rate / (100.0 + rate)
            base_total += item["precioUnitario"] - iva
            iva_total += iva * percentages.get(item["tasaAplica"], 0) / 100.0
        renta = base_total * percentages["renta"] / 100.0
        tolerance = 2 * currency.rounding
        for expected, withheld in (
            (iva_total, self.amount_iva * factor),
            (renta, self.amount_renta * factor),
        ):
            if abs(expected - withheld) > tolerance:
                raise UserError(
                    self.env._(
                        "%(certificate)s: se retuvo %(withheld)s y Tesakã "
                        "calcularía %(expected)s. Revise la base, el impuesto y el "
                        "importe de la retención en el pago.",
                        certificate=self.display_name,
                        withheld=currency.format(withheld),
                        expected=currency.format(expected),
                    )
                )

    def _l10n_py_matches_tesaka(self, identification, invoice, date, total):
        """Si un comprobante exportado por Tesakã corresponde a este registro."""
        self.ensure_one()
        move = self.move_id
        currency, factor, exchange_rate = self._l10n_py_export_currency()
        withheld = self.amount_total * factor
        # el total puede venir en la moneda de la retención o en guaraníes
        same_total = abs(total - withheld) <= 2 * currency.rounding or (
            exchange_rate
            and abs(total - withheld * exchange_rate)
            <= 2 * currency.rounding * exchange_rate
        )
        return bool(
            same_total
            and identification in (self.partner_id.l10n_py_ruc, self.partner_id.vat)
            and invoice in (move.l10n_latam_document_number, move.ref, move.name)
            and date == fields.Date.to_string(self.date)
        )

    def _l10n_py_tesaka_data(self):
        """Comprobante según el anexo 1 de la especificación de importación."""
        self.ensure_one()
        percentages, concepts = self._l10n_py_get_percentages()
        currency, factor, exchange_rate = self._l10n_py_export_currency()
        detail = self._l10n_py_tesaka_detalle(currency, factor)
        self._l10n_py_check_tesaka_amounts(detail, percentages, currency, factor)
        now = fields.Datetime.context_timestamp(self, fields.Datetime.now())
        withholding = {
            "fecha": fields.Date.to_string(self.date),
            "moneda": currency.name,
            "retencionRenta": bool(percentages["renta"]),
            "conceptoRenta": concepts["renta"],
            "rentaPorcentaje": percentages["renta"],
            "rentaCabezasBase": 0,
            "rentaCabezasCantidad": 0,
            "rentaToneladasBase": 0,
            "rentaToneladasCantidad": 0,
            "retencionIva": bool(percentages["10"] or percentages["5"]),
            "conceptoIva": concepts["iva"],
            "ivaPorcentaje5": percentages["5"],
            "ivaPorcentaje10": percentages["10"],
        }
        if exchange_rate:
            withholding["tipoCambio"] = exchange_rate
        return {
            "atributos": {
                "fechaCreacion": now.strftime("%Y-%m-%d"),
                "fechaHoraCreacion": now.strftime("%Y-%m-%d %H:%M:%S"),
            },
            "informado": self._l10n_py_tesaka_informado(),
            "transaccion": self._l10n_py_tesaka_transaccion(),
            "detalle": detail,
            "retencion": withholding,
        }


def _rate_label(rate):
    return f"Operaciones gravadas al {rate}%" if rate else "Operaciones exentas"


class L10nPyWithholdingCertificateLine(models.Model):
    _name = "l10n_py.withholding.certificate.line"
    _description = "Impuesto retenido (Paraguay)"

    certificate_id = fields.Many2one(
        "l10n_py.withholding.certificate", required=True, ondelete="cascade", index=True
    )
    company_id = fields.Many2one(related="certificate_id.company_id")
    currency_id = fields.Many2one(related="certificate_id.currency_id")
    tax_id = fields.Many2one("account.tax", string="Retención", required=True)
    base_amount = fields.Monetary(string="Base", required=True)
    amount = fields.Monetary(string="Importe retenido", required=True)
