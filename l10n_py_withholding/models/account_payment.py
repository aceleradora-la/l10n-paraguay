# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError


class AccountPayment(models.Model):
    _inherit = "account.payment"

    l10n_py_certificate_ids = fields.One2many(
        "l10n_py.withholding.certificate",
        "payment_id",
        string="Comprobantes de retención",
    )
    l10n_py_certificate_count = fields.Integer(
        compute="_compute_l10n_py_certificate_count"
    )

    @api.depends("l10n_py_certificate_ids.state")
    def _compute_l10n_py_certificate_count(self):
        for payment in self:
            payment.l10n_py_certificate_count = len(
                payment.l10n_py_certificate_ids.filtered(
                    lambda certificate: certificate.state != "cancelled"
                )
            )

    def _l10n_py_withholding_lines(self):
        """Líneas de retención practicada que llevan comprobante."""
        self.ensure_one()
        if not self.should_withhold_tax:
            return self.env["account.payment.withholding.line"]
        return self.withholding_line_ids.filtered(
            lambda line: (
                line.tax_id.l10n_py_withholding_type
                and line.tax_id.type_tax_use == "purchase"
            )
        )

    def _l10n_py_create_certificates(self):
        Certificate = self.env["l10n_py.withholding.certificate"]
        for payment in self:
            lines = payment._l10n_py_withholding_lines()
            if not lines or payment.l10n_py_certificate_count:
                continue
            if any(not line.l10n_py_move_id for line in lines):
                raise UserError(
                    self.env._(
                        "Indique la factura en cada línea de retención: el "
                        "comprobante se emite por factura."
                    )
                )
            Certificate.create(
                [
                    {
                        "payment_id": payment.id,
                        "move_id": move.id,
                        "company_id": payment.company_id.id,
                        "partner_id": move.commercial_partner_id.id,
                        "date": payment.date,
                        "currency_id": payment.currency_id.id,
                        "line_ids": [
                            fields.Command.create(
                                {
                                    "tax_id": line.tax_id.id,
                                    "base_amount": line.base_amount,
                                    "amount": line.amount,
                                }
                            )
                            for line in move_lines
                        ],
                    }
                    for move, move_lines in lines.grouped("l10n_py_move_id").items()
                ]
            )

    def _l10n_py_cancel_certificates(self):
        certificates = self.l10n_py_certificate_ids.filtered(
            lambda certificate: certificate.state != "cancelled"
        )
        issued = certificates.filtered(lambda c: c.state == "issued")
        if issued:
            raise UserError(
                self.env._(
                    "El pago tiene comprobantes de retención emitidos (%(numbers)s). "
                    "Anúlelos primero en Tesakã y después márquelos como anulados "
                    "en Odoo.",
                    numbers=", ".join(issued.mapped("number")),
                )
            )
        certificates.state = "cancelled"

    def action_post(self):
        res = super().action_post()
        self._l10n_py_create_certificates()
        return res

    def action_draft(self):
        self._l10n_py_cancel_certificates()
        return super().action_draft()

    def action_cancel(self):
        self._l10n_py_cancel_certificates()
        return super().action_cancel()

    def action_l10n_py_open_certificates(self):
        self.ensure_one()
        return self.l10n_py_certificate_ids._get_records_action(
            name=self.env._("Comprobantes de retención")
        )
