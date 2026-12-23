# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import Command, fields

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_py_account.tests.common import get_supplier_timbrado


class WithholdingCommon(AccountTestInvoicingCommon):
    @classmethod
    @AccountTestInvoicingCommon.setup_country("py")
    @AccountTestInvoicingCommon.setup_chart_template("py")
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.pyg = cls.env.ref("base.PYG")
        cls.usd = cls.env.ref("base.USD")
        cls.usd.active = True
        cls.env["res.currency.rate"].search(
            [("company_id", "in", (cls.company.id, False))]
        ).unlink()
        cls.env["res.currency.rate"].create(
            {
                "name": "2026-01-01",
                "currency_id": cls.usd.id,
                "company_id": cls.company.id,
                "inverse_company_rate": 6500.0,
            }
        )
        cls.vat_10 = cls.chart_tax("py_tax_vat_10_compras")
        cls.vat_5 = cls.chart_tax("py_tax_vat_5_compras")
        cls.vat_0 = cls.chart_tax("py_tax_vat_exento_compras")
        cls.company.withholding_tax_base_account_id = cls.env["account.account"].create(
            {
                "name": "Base de retenciones",
                "code": "990001",
                "account_type": "asset_current",
            }
        )
        cls.outstanding_account = cls.env["account.account"].create(
            {
                "name": "Pagos pendientes",
                "code": "990002",
                "account_type": "asset_current",
                "reconcile": True,
            }
        )
        cls.supplier = cls.env["res.partner"].create(
            {
                "name": "Proveedor local",
                "is_company": True,
                "country_id": cls.env.ref("base.py").id,
                "l10n_latam_identification_type_id": cls.env.ref(
                    "l10n_py_base.it_ruc"
                ).id,
                "vat": "80012345-0",
                "street": "Calle 1",
                "city": "Asunción",
            }
        )
        cls.supplier_2 = cls.supplier.copy(
            {"name": "Otro proveedor", "vat": "80000519-8"}
        )
        cls.foreign_supplier = cls.env["res.partner"].create(
            {
                "name": "Proveedor del exterior",
                "is_company": True,
                "country_id": cls.env.ref("base.us").id,
                "vat": "123456789",
                "email": "supplier@example.com",
                "street": "Main St",
                "city": "Miami",
            }
        )
        cls.bill_count = 0

    @classmethod
    def chart_tax(cls, xmlid):
        return cls.env["account.chart.template"].with_company(cls.company).ref(xmlid)

    @classmethod
    def create_bill(cls, lines, partner=None, date="2026-07-05", **vals):
        """Factura (o nota de crédito) confirmada; ``lines``: (importe, impuesto)."""
        cls.bill_count += 1
        document_type = cls.env.ref("l10n_py_account.dc_py_f")
        move = cls.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": (partner or cls.supplier).id,
                "invoice_date": date,
                "date": date,
                "l10n_latam_document_type_id": document_type.id,
                "l10n_latam_document_number": f"001-001-{cls.bill_count:07d}",
                "l10n_py_supplier_timbrado_id": get_supplier_timbrado(
                    cls.env, partner or cls.supplier, "12345678"
                ).id,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Servicio",
                            "price_unit": price,
                            "tax_ids": [Command.set(tax.ids)],
                        }
                    )
                    for price, tax in lines
                ],
                **vals,
            }
        )
        move.action_post()
        return move

    @classmethod
    def payment_wizard(cls, moves, date="2026-07-20", **vals):
        return (
            cls.env["account.payment.register"]
            .with_context(active_model="account.move", active_ids=moves.ids)
            .create({"payment_date": date, **vals})
        )

    def pay(self, moves, date="2026-07-20", **vals):
        wizard = self.payment_wizard(moves, date, **vals)
        if wizard.withholding_line_ids and not wizard.withholding_payment_account_id:
            wizard.withholding_outstanding_account_id = self.outstanding_account
        return wizard._create_payments()

    def withheld(self, move, date="2026-07-20"):
        """``{impuesto: importe}`` que corresponde retener."""
        return {
            tax: amount
            for tax, _base, amount in move._l10n_py_get_withholdings(
                fields.Date.to_date(date)
            )
        }
