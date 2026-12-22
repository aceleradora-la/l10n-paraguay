# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command, api, fields, models
from odoo.exceptions import UserError


class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    l10n_py_withhold_per_payment = fields.Boolean(
        compute="_compute_l10n_py_withhold_per_payment"
    )

    def _l10n_py_auto_withholding(self):
        """Pagos a proveedores de una empresa paraguaya: las retenciones salen de
        la factura y no de los impuestos de sus líneas."""
        self.ensure_one()
        return (
            self.company_id.account_fiscal_country_id.code == "PY"
            and self.payment_type == "outbound"
            and "in_invoice" in self.line_ids.move_id.mapped("move_type")
        )

    @api.depends("display_withholding", "company_id", "payment_type")
    def _compute_l10n_py_withhold_per_payment(self):
        for wizard in self:
            wizard.l10n_py_withhold_per_payment = (
                not wizard.display_withholding and wizard._l10n_py_auto_withholding()
            )

    def _l10n_py_paid_fractions(self, lines, scale=1.0):
        """Parte de cada factura que cancelan ``lines``. Las notas de crédito que
        entran en el mismo pago descuentan de las facturas más antiguas."""
        credit = sum(
            line.amount_residual_currency
            for line in lines
            if line.move_id.move_type == "in_refund"
        )
        fractions = {}
        bills = lines.move_id.filtered(lambda m: m.move_type == "in_invoice")
        for bill in bills.sorted(lambda m: (m.invoice_date, m.id)):
            residual = -sum((lines & bill.line_ids).mapped("amount_residual_currency"))
            applied = min(credit, residual)
            credit -= applied
            fractions[bill.id] = (
                (residual - applied) * scale / bill.amount_total
                if bill.amount_total
                else 0.0
            )
        return fractions

    def _l10n_py_wizard_fractions(self):
        """Partes pagadas según el importe que se ve en el asistente."""
        self.ensure_one()
        full = self._get_total_amounts_to_pay(self.batches)["full_amount"]
        scale = min(self.amount / full, 1.0) if full else 0.0
        return self._l10n_py_paid_fractions(self.batches[0]["lines"], scale)

    @api.depends("can_edit_wizard", "display_withholding", "payment_date")
    def _compute_withholding_line_ids(self):
        paraguayan = self.filtered(
            lambda w: (
                w.display_withholding
                and w.can_edit_wizard
                and w._l10n_py_auto_withholding()
            )
        )
        for wizard in paraguayan:
            bills = wizard.batches[0]["lines"].move_id
            commands = [Command.clear()]
            for bill in bills:
                for vals in bill._l10n_py_prepare_withholding_line_vals(
                    wizard.payment_date
                ):
                    base = vals.pop("base")
                    amount = vals.pop("tax_amount")
                    rate = bill.invoice_currency_rate or 1.0
                    company_currency = bill.company_currency_id
                    commands.append(
                        Command.create(
                            {
                                **vals,
                                "source_tax_id": vals["tax_id"],
                                "source_currency_id": bill.currency_id.id,
                                "source_base_amount_currency": base,
                                "source_base_amount": company_currency.round(
                                    base / rate
                                ),
                                "source_tax_amount_currency": amount,
                                "source_tax_amount": company_currency.round(
                                    amount / rate
                                ),
                            }
                        )
                    )
            wizard.withholding_line_ids = commands
        return super(
            AccountPaymentRegister, self - paraguayan
        )._compute_withholding_line_ids()

    def _create_payment_vals_from_wizard(self, batch_result):
        vals = super()._create_payment_vals_from_wizard(batch_result)
        lines = self.withholding_line_ids.filtered("l10n_py_move_id")
        if self.should_withhold_tax and len(lines.l10n_py_move_id) > 1:
            full = self._get_total_amounts_to_pay(self.batches)["full_amount"]
            if self.currency_id.compare_amounts(self.amount, full) < 0:
                raise UserError(
                    self.env._(
                        "Registre los pagos parciales factura por factura: con "
                        "varias facturas no se puede saber cuánto retener de cada una."
                    )
                )
        return vals

    def _create_payment_vals_from_batch(self, batch_result):
        """Al pagar varios proveedores o facturas a la vez, Odoo no muestra las
        líneas de retención: se calculan aquí para no pagar sin retener."""
        vals = super()._create_payment_vals_from_batch(batch_result)
        if vals["payment_type"] != "outbound" or not self._l10n_py_auto_withholding():
            return vals
        currency = self.env["res.currency"].browse(vals["currency_id"])
        fractions = self._l10n_py_paid_fractions(batch_result["lines"])
        commands = []
        for bill in batch_result["lines"].move_id:
            for line_vals in bill._l10n_py_prepare_withholding_line_vals(
                self.payment_date
            ):
                base = currency.round(line_vals.pop("base") * fractions[bill.id])
                amount = currency.round(
                    line_vals.pop("tax_amount") * fractions[bill.id]
                )
                if base > 0:
                    commands.append(
                        Command.create(
                            {**line_vals, "base_amount": base, "amount": amount}
                        )
                    )
        if not commands:
            return vals
        vals["withholding_line_ids"] = commands
        vals["should_withhold_tax"] = True
        if not self.payment_method_line_id.payment_account_id:
            account = (
                self.env["account.payment"]
                .search(
                    [
                        (
                            "payment_method_line_id",
                            "=",
                            self.payment_method_line_id.id,
                        ),
                        ("outstanding_account_id", "!=", False),
                    ],
                    limit=1,
                    order="id desc",
                )
                .outstanding_account_id
            )
            if not account:
                raise UserError(
                    self.env._(
                        "Para retener, configure la cuenta de pagos pendientes del "
                        "método de pago en el diario %(journal)s.",
                        journal=self.journal_id.display_name,
                    )
                )
            vals["outstanding_account_id"] = account.id
        return vals


class AccountPaymentRegisterWithholdingLine(models.TransientModel):
    _inherit = "account.payment.register.withholding.line"

    @api.depends("payment_register_id.amount", "payment_register_id.can_edit_wizard")
    def _compute_comodel_percentage_paid_factor(self):
        paraguayan = self.filtered(
            lambda line: (
                line.l10n_py_move_id and line.payment_register_id.can_edit_wizard
            )
        )
        for wizard, lines in paraguayan.grouped("payment_register_id").items():
            fractions = wizard._l10n_py_wizard_fractions()
            for line in lines:
                line.comodel_percentage_paid_factor = fractions.get(
                    line.l10n_py_move_id._origin.id, 0.0
                )
        return super(
            AccountPaymentRegisterWithholdingLine, self - paraguayan
        )._compute_comodel_percentage_paid_factor()
