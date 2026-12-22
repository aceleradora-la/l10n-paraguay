# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import Form, tagged

from .common import WithholdingCommon


@tagged("post_install", "-at_install")
class TestWithholdingPayment(WithholdingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.l10n_py_iva_withholding_agent = "designated"

    def _withheld_balance(self, payment):
        account = (
            self.chart_tax("py_ret_iva_30_10")
            .invoice_repartition_line_ids[1]
            .account_id
        )
        return -sum(
            payment.move_id.line_ids.filtered(
                lambda line: line.account_id == account
            ).mapped("balance")
        )

    def _liquidity(self, payment):
        return -sum(payment._seek_for_lines()[0].mapped("balance"))

    def test_full_payment(self):
        bill = self.create_bill([(2000000, self.vat_10)])
        payment = self.pay(bill)
        self.assertEqual(payment.amount, 2200000)
        self.assertEqual(self._withheld_balance(payment), 60000)
        self.assertEqual(self._liquidity(payment), 2140000)
        self.assertTrue(
            payment.move_id.currency_id.is_zero(
                sum(payment.move_id.line_ids.mapped("balance"))
            )
        )
        self.assertEqual(bill.amount_residual, 0)

    def test_no_withholding(self):
        bill = self.create_bill([(500000, self.vat_10)])
        payment = self.pay(bill)
        self.assertFalse(payment.should_withhold_tax)
        self.assertFalse(payment.l10n_py_certificate_ids)

    def test_wizard_form(self):
        """El asistente recalcula con el importe, la fecha y el impuesto"""
        bill = self.create_bill([(2000000, self.vat_10)])
        form = Form(
            self.env["account.payment.register"].with_context(
                active_model="account.move", active_ids=bill.ids
            )
        )
        form.payment_date = "2026-07-20"
        self.assertTrue(form.should_withhold_tax)
        with form.withholding_line_ids.edit(0) as line:
            self.assertEqual(line.base_amount, 2000000)
            self.assertEqual(line.amount, 60000)
        self.assertEqual(form.withholding_net_amount, 2140000)
        form.amount = 1100000
        with form.withholding_line_ids.edit(0) as line:
            self.assertEqual(line.base_amount, 1000000)
            self.assertEqual(line.amount, 30000)
            line.tax_id = self.chart_tax("py_ret_iva_70_10")
            self.assertEqual(line.amount, 70000)

    def test_partial_payments(self):
        """Dos pagos parciales retienen, sumados, lo mismo que uno total"""
        bill = self.create_bill([(2000000, self.vat_10)])
        first = self.pay(bill, amount=550000)
        self.assertEqual(self._withheld_balance(first), 15000)
        second = self.pay(bill, date="2026-07-25")
        self.assertEqual(second.amount, 1650000)
        self.assertEqual(self._withheld_balance(second), 45000)

    def test_grouped_bills(self):
        """Un pago por varias facturas retiene y documenta cada una"""
        bills = self.create_bill([(800000, self.vat_10)]) | self.create_bill(
            [(700000, self.vat_10)]
        )
        payment = self.pay(bills, group_payment=True)
        self.assertEqual(len(payment), 1)
        self.assertEqual(self._withheld_balance(payment), 45000)
        self.assertEqual(payment.l10n_py_certificate_ids.move_id, bills)
        self.assertEqual(
            sorted(payment.l10n_py_certificate_ids.mapped("amount_total")),
            [21000, 24000],
        )

    def test_grouped_partial_blocked(self):
        bills = self.create_bill([(2000000, self.vat_10)]) | self.create_bill(
            [(3000000, self.vat_10)]
        )
        with self.assertRaisesRegex(UserError, "factura por factura"):
            self.pay(bills, group_payment=True, amount=1000000)

    def test_refund_in_group(self):
        """La nota de crédito que se descuenta en el pago reduce la base"""
        bill = self.create_bill([(4000000, self.vat_10)])
        refund = self.create_bill(
            [(1000000, self.vat_10)],
            move_type="in_refund",
            l10n_latam_document_type_id=self.env.ref("l10n_py_account.dc_py_nc").id,
        )
        payment = self.pay(bill | refund, group_payment=True)
        self.assertEqual(payment.amount, 3300000)
        self.assertEqual(self._withheld_balance(payment), 90000)

    def test_several_suppliers(self):
        """Pagos masivos: Odoo estándar no retendría"""
        bills = self.create_bill([(2000000, self.vat_10)]) | self.create_bill(
            [(3000000, self.vat_10)], partner=self.supplier_2
        )
        wizard = self.payment_wizard(bills)
        self.assertTrue(wizard.l10n_py_withhold_per_payment)
        wizard.payment_method_line_id.payment_account_id = self.outstanding_account
        payments = wizard._create_payments().sorted("amount")
        self.assertEqual(len(payments), 2)
        self.assertEqual(
            [self._withheld_balance(payment) for payment in payments], [60000, 90000]
        )
        self.assertEqual(
            [self._liquidity(payment) for payment in payments], [2140000, 3210000]
        )
        self.assertEqual(sum(bills.mapped("amount_residual")), 0)

    def test_several_suppliers_without_account(self):
        bills = self.create_bill([(2000000, self.vat_10)]) | self.create_bill(
            [(3000000, self.vat_10)], partner=self.supplier_2
        )
        wizard = self.payment_wizard(bills)
        wizard.payment_method_line_id.payment_account_id = False
        with self.assertRaisesRegex(UserError, "pagos pendientes"):
            wizard._create_payments()

    def test_ungrouped_bills(self):
        bills = self.create_bill([(2000000, self.vat_10)]) | self.create_bill(
            [(3000000, self.vat_10)]
        )
        wizard = self.payment_wizard(bills, group_payment=False)
        wizard.payment_method_line_id.payment_account_id = self.outstanding_account
        payments = wizard._create_payments()
        self.assertEqual(len(payments), 2)
        self.assertEqual(
            sorted(payments.l10n_py_certificate_ids.mapped("amount_total")),
            [60000, 90000],
        )

    def test_foreign_currency(self):
        """Factura en dólares pagada en dólares y en guaraníes"""
        bill = self.create_bill([(1000, self.vat_10)], currency_id=self.usd.id)
        payment = self.pay(bill, amount=550, currency_id=self.usd.id)
        self.assertEqual(payment.withholding_line_ids.amount, 15)
        self.assertEqual(self._withheld_balance(payment), 97500)
        payment = self.pay(bill, date="2026-07-25", currency_id=self.pyg.id)
        self.assertEqual(payment.amount, 3575000)
        self.assertEqual(self._withheld_balance(payment), 97500)

    def test_non_resident_payment(self):
        self.foreign_supplier.with_company(
            self.company
        ).l10n_py_renta_withholding_tax_id = self.chart_tax("py_ret_inr_10")
        bill = self.create_bill([(1000000, self.vat_10)], partner=self.foreign_supplier)
        payment = self.pay(bill)
        self.assertEqual(len(payment.withholding_line_ids), 2)
        self.assertEqual(len(payment.l10n_py_certificate_ids), 1)
        self.assertEqual(payment.l10n_py_certificate_ids.amount_iva, 100000)

    def test_manual_line_needs_bill(self):
        payment = self.env["account.payment"].create(
            {
                "payment_type": "outbound",
                "partner_type": "supplier",
                "partner_id": self.supplier.id,
                "amount": 1100000,
                "date": "2026-07-20",
                "should_withhold_tax": True,
                "outstanding_account_id": self.outstanding_account.id,
                "withholding_line_ids": [
                    Command.create(
                        {
                            "name": "X",
                            "tax_id": self.chart_tax("py_ret_iva_30_10").id,
                            "base_amount": 1000000,
                        }
                    )
                ],
            }
        )
        with self.assertRaisesRegex(UserError, "Indique la factura"):
            payment.action_post()

    def test_customer_payment_suffered(self):
        """Retención sufrida en una cobranza: sin comprobante propio"""
        payment = self.env["account.payment"].create(
            {
                "payment_type": "inbound",
                "partner_type": "customer",
                "partner_id": self.supplier.id,
                "amount": 1100000,
                "date": "2026-07-20",
                "should_withhold_tax": True,
                "outstanding_account_id": self.outstanding_account.id,
                "withholding_line_ids": [
                    Command.create(
                        {
                            "name": "001-001-0000009",
                            "tax_id": self.chart_tax("py_ret_iva_sufrida_30_10").id,
                            "base_amount": 1000000,
                        }
                    )
                ],
            }
        )
        payment.action_post()
        self.assertEqual(payment.withholding_line_ids.amount, 30000)
        self.assertFalse(payment.l10n_py_certificate_ids)
