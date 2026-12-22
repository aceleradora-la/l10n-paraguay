# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from .res_partner import IVA_REGIMES

# Art. 44, num. 1 del anexo al Decreto 3107/2019
MINIMUM_DAILY_WAGES = 10


class AccountMove(models.Model):
    _inherit = "account.move"

    l10n_py_iva_withholding_regime = fields.Selection(
        IVA_REGIMES,
        string="Operación (retención de IVA)",
        compute="_compute_l10n_py_withholding_defaults",
        store=True,
        readonly=False,
        precompute=True,
    )
    l10n_py_renta_withholding_tax_id = fields.Many2one(
        "account.tax",
        string="Retención de renta",
        compute="_compute_l10n_py_withholding_defaults",
        store=True,
        readonly=False,
        precompute=True,
        check_company=True,
        domain="[('l10n_py_withholding_type', '=', 'renta'),"
        " ('type_tax_use', '=', 'purchase')]",
        help="Concepto de IRE o INR que se retiene al pagar esta factura.",
    )

    @api.depends("partner_id", "company_id", "move_type")
    def _compute_l10n_py_withholding_defaults(self):
        for move in self:
            partner = move.partner_id.commercial_partner_id.with_company(
                move.company_id
            )
            is_bill = move.move_type == "in_invoice"
            move.l10n_py_iva_withholding_regime = is_bill and (
                partner.l10n_py_iva_withholding_regime or "general"
            )
            move.l10n_py_renta_withholding_tax_id = (
                partner.l10n_py_renta_withholding_tax_id if is_bill else False
            )

    # ------------------------------------------------------------------
    # Cálculo de retenciones
    # ------------------------------------------------------------------

    def _l10n_py_month_taxed_purchases(self, payment_date):
        """Compras gravadas al proveedor, sin IVA y en guaraníes, del mes de la
        factura y registradas hasta la fecha de pago (netas de notas de crédito)."""
        self.ensure_one()
        invoice_date = self.invoice_date or payment_date
        month_start = invoice_date.replace(day=1)
        month_end = month_start + relativedelta(months=1, days=-1)
        moves = self.search(
            [
                ("company_id", "=", self.company_id.id),
                (
                    "commercial_partner_id",
                    "=",
                    self.commercial_partner_id.id,
                ),
                ("move_type", "in", ("in_invoice", "in_refund")),
                ("state", "=", "posted"),
                ("invoice_date", ">=", month_start),
                ("invoice_date", "<=", min(month_end, payment_date)),
            ]
        )
        pyg = self.env.ref("base.PYG")
        total = 0.0
        for move in moves | self:
            amount = move.l10n_py_base_total / (move.invoice_currency_rate or 1.0)
            if move.company_currency_id != pyg:
                amount = move.company_currency_id._convert(
                    amount, pyg, move.company_id, move.invoice_date or payment_date
                )
            total += -amount if move.move_type == "in_refund" else amount
        return total

    def _l10n_py_iva_withholding_percentages(self, payment_date):
        """``({tasa de IVA: porcentaje a retener}, concepto Tesakã)``."""
        self.ensure_one()
        company = self.company_id
        partner = self.commercial_partner_id
        if not self.l10n_py_amount_iva_total:
            return {}, False
        if partner._l10n_py_tesaka_situation() == "NO_RESIDENTE":
            if company.l10n_py_withhold_non_residents:
                return {10: 100, 5: 100}, "IVA.2"
            return {}, False
        agent = company.l10n_py_iva_withholding_agent
        if (
            not agent
            or partner._l10n_py_tesaka_situation() != "CONTRIBUYENTE"
            or partner._l10n_py_is_iva_withholding_exempt(company, payment_date)
        ):
            return {}, False
        threshold = MINIMUM_DAILY_WAGES * self.env["l10n_py.daily.wage"]._get_amount(
            payment_date
        )
        if self._l10n_py_month_taxed_purchases(payment_date) < threshold:
            return {}, False
        regime = self.l10n_py_iva_withholding_regime or "general"
        if regime == "agricultural":
            percentages = {10: 10, 5: 10}
        elif agent == "exporter" and regime == "general":
            percentages = {10: 70, 5: 30}
        else:
            percentages = {10: 30, 5: 30}
        return percentages, "IVA.1"

    def _l10n_py_find_iva_withholding_tax(self, iva_rate, percentage, concept):
        self.ensure_one()
        Tax = self.env["account.tax"]
        tax = Tax.search(
            [
                *Tax._check_company_domain(self.company_id),
                ("type_tax_use", "=", "purchase"),
                ("is_withholding_tax_on_payment", "=", True),
                ("l10n_py_withholding_type", "=", "iva"),
                ("l10n_py_withholding_iva_rate", "=", str(iva_rate)),
                ("l10n_py_withholding_percentage", "=", percentage),
                ("l10n_py_tesaka_concept", "=", concept),
            ],
            limit=1,
        )
        if not tax:
            raise UserError(
                self.env._(
                    "Falta el impuesto de retención del %(percentage)s%% del IVA "
                    "(tasa %(rate)s%%, concepto %(concept)s) en %(company)s.",
                    percentage=percentage,
                    rate=iva_rate,
                    concept=concept,
                    company=self.company_id.display_name,
                )
            )
        return tax

    def _l10n_py_withholding_base(self, tax):
        """Base de ``tax`` en la moneda de la factura, por el total de ella."""
        self.ensure_one()
        if tax.l10n_py_withholding_type == "iva":
            return (
                self.l10n_py_base_10
                if tax.l10n_py_withholding_iva_rate == "10"
                else self.l10n_py_base_5
            )
        return self.l10n_py_total_operation - self.l10n_py_amount_iva_total

    def _l10n_py_get_withholdings(self, payment_date):
        """Retenciones que corresponden al pagar la factura completa: lista de
        ``(impuesto, base, importe)`` en la moneda de la factura.

        El IVA se calcula sobre el impuesto liquidado en el comprobante y la
        renta sobre el importe sin IVA, igual que Tesakã.
        """
        self.ensure_one()
        if (
            self.move_type != "in_invoice"
            or self.company_id.account_fiscal_country_id.code != "PY"
        ):
            return []
        result = []
        percentages, concept = self._l10n_py_iva_withholding_percentages(payment_date)
        for rate, iva in (
            (10, self.l10n_py_amount_iva_10),
            (5, self.l10n_py_amount_iva_5),
        ):
            if percentages.get(rate) and iva:
                tax = self._l10n_py_find_iva_withholding_tax(
                    rate, percentages[rate], concept
                )
                amount = self.currency_id.round(iva * percentages[rate] / 100.0)
                result.append((tax, self._l10n_py_withholding_base(tax), amount))
        renta_tax = self.l10n_py_renta_withholding_tax_id
        if renta_tax:
            base = self._l10n_py_withholding_base(renta_tax)
            amount = self.currency_id.round(
                base * renta_tax.l10n_py_withholding_percentage / 100.0
            )
            result.append((renta_tax, base, amount))
        return [item for item in result if item[1] > 0 and item[2] > 0]

    def _l10n_py_prepare_withholding_line_vals(self, payment_date):
        """Valores comunes de las líneas de retención del pago."""
        self.ensure_one()
        withholdings = self._l10n_py_get_withholdings(payment_date)
        if not withholdings:
            return []
        account = (
            self.company_id.withholding_tax_base_account_id
            or self.invoice_line_ids.filtered(
                lambda line: line.display_type == "product"
            ).account_id[:1]
        )
        return [
            {
                "name": self.l10n_latam_document_number or self.ref or self.name,
                "tax_id": tax.id,
                "account_id": account.id,
                "l10n_py_move_id": self.id,
                "base": base,
                "tax_amount": amount,
            }
            for tax, base, amount in withholdings
        ]
