# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import io
import zipfile
from unittest.mock import patch

import openpyxl

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_py_account.tests.common import get_supplier_timbrado

from ..wizard import l10n_py_vat_book_wizard as wizard_module


@tagged("post_install", "-at_install", "post_install_l10n", "l10n_py")
class TestVatBook(AccountTestInvoicingCommon):
    @classmethod
    @AccountTestInvoicingCommon.setup_country("py")
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.ruc_type = cls.env.ref("l10n_py_base.it_ruc")
        cls.company.partner_id.write(
            {"l10n_latam_identification_type_id": cls.ruc_type.id, "vat": "80000001"}
        )
        if "l10n_py_ruc" in cls.company._fields:
            cls.company.l10n_py_ruc = "80000001"
        cls.customer = cls._partner("Cliente; SA", "80012345")
        cls.supplier = cls._partner("Proveedor SA", "80054321")
        cls.consumer = cls.env["res.partner"].create(
            {
                "name": "María González",
                "country_id": cls.env.ref("base.py").id,
                "l10n_latam_identification_type_id": cls.env.ref(
                    "l10n_py_base.it_ci"
                ).id,
                "vat": "1.234.567",
                "l10n_py_taxpayer_type": "2",
                "l10n_py_doc_type": "1",
                "l10n_py_doc_number": "1.234.567",
            }
        )
        cls.sale_journal = cls.company_data["default_journal_sale"].copy(
            {"name": "Ventas PY", "code": "VPY", "l10n_latam_use_documents": True}
        )
        cls.purchase_journal = cls.company_data["default_journal_purchase"].copy(
            {"name": "Compras PY", "code": "CPY", "l10n_latam_use_documents": True}
        )
        cls.auth_invoice = cls._authorization("f", "11111111")
        cls.auth_credit = cls._authorization("nc", "22222222")
        cls.auth_debit = cls._authorization("nd", "33333333")
        cls.sale_10 = cls._tax("py_tax_vat_10_ventas")
        cls.sale_5 = cls._tax("py_tax_vat_5_ventas")
        cls.sale_0 = cls._tax("py_tax_vat_exento_ventas")
        cls.purchase_10 = cls._tax("py_tax_vat_10_compras")
        cls.date = fields.Date.today().replace(day=1)

    @classmethod
    def _partner(cls, name, ruc):
        return cls.env["res.partner"].create(
            {
                "name": name,
                "is_company": True,
                "country_id": cls.env.ref("base.py").id,
                "l10n_latam_identification_type_id": cls.ruc_type.id,
                "vat": ruc,
                "l10n_py_taxpayer_type": "1",
            }
        )

    @classmethod
    def _tax(cls, xmlid):
        return cls.env.ref(f"account.{cls.company.id}_{xmlid}")

    @classmethod
    def _authorization(cls, doc_type, timbrado, medium="printed"):
        today = fields.Date.today()
        return cls.env["account.authorization"].create(
            {
                "name": timbrado,
                "date_from": today.replace(month=1, day=1),
                "date_to": today.replace(year=today.year + 1, month=12, day=31),
                "invoice_number_from": 1,
                "invoice_number_to": 1000,
                "l10n_latam_document_type_id": cls.env.ref(
                    f"l10n_py_account.dc_py_{doc_type}"
                ).id,
                "company_id": cls.company.id,
                "l10n_py_document_medium": medium,
            }
        )

    def _move(self, move_type, lines, post=True, **vals):
        sale = move_type.startswith("out")
        move = self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": (self.customer if sale else self.supplier).id,
                "journal_id": (self.sale_journal if sale else self.purchase_journal).id,
                "invoice_date": self.date,
                "date": self.date,
                "currency_id": self.env.ref("base.PYG").id,
                "invoice_payment_term_id": False,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Línea",
                            "quantity": 1,
                            "price_unit": price,
                            "tax_ids": [Command.set(tax.ids)],
                        }
                    )
                    for price, tax in lines
                ],
                **vals,
            }
        )
        if post:
            move.action_post()
        return move

    def _bill(self, lines, number="1-2-250", move_type="in_invoice", **vals):
        partner = self.env["res.partner"].browse(vals.get("partner_id"))
        values = {
            "l10n_latam_document_number": number,
            "l10n_py_supplier_timbrado_id": get_supplier_timbrado(
                self.env, partner or self.supplier, "44444444"
            ).id,
            "l10n_py_supplier_medium": "printed",
            **vals,
        }
        if "l10n_latam_document_type_id" not in values:
            doc_type = "nc" if move_type == "in_refund" else "f"
            values["l10n_latam_document_type_id"] = self.env.ref(
                f"l10n_py_account.dc_py_{doc_type}"
            ).id
        return self._move(move_type, lines, **values)

    def _wizard(self, **vals):
        return self.env["l10n_py.vat.book.wizard"].create(
            {
                "company_id": self.company.id,
                "month": str(self.date.month),
                "year": str(self.date.year),
                **vals,
            }
        )

    def _read_zip(self, content):
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            return {name: archive.read(name) for name in archive.namelist()}

    def _export(self, **vals):
        """Exporta y devuelve ``(wizard, filas)``."""
        wizard = self._wizard(**vals)
        wizard.action_export_rg90()
        self.assertFalse(wizard.issues)
        [(name, content)] = self._read_zip(base64.b64decode(wizard.file_data)).items()
        self.assertEqual(name.rsplit(".", 1)[0], wizard.file_name[:-4])
        separator = ";" if wizard.file_format == "csv" else "\t"
        rows = content.decode().split("\r\n")
        self.assertEqual(rows.pop(), "")
        return wizard, [row.split(separator) for row in rows]

    def _issues(self):
        wizard = self._wizard()
        wizard.action_export_rg90()
        self.assertFalse(wizard.file_data)
        return wizard.issues

    # ============== ARCHIVO RG 90 ==============

    def test_sale_row(self):
        self._move(
            "out_invoice",
            [(1000000, self.sale_10), (200000, self.sale_5), (50000, self.sale_0)],
        )
        wizard, rows = self._export()
        date = self.date.strftime("%d/%m/%Y")
        self.assertEqual(
            wizard.file_name, f"80000001_REG_{self.date.strftime('%m%Y')}_V0001.zip"
        )
        self.assertEqual(
            rows,
            [
                [
                    "1",
                    "11",
                    "80012345",
                    "Cliente SA",
                    "109",
                    date,
                    "11111111",
                    "001-001-0000001",
                    "1100000",
                    "210000",
                    "50000",
                    "1360000",
                    "1",
                    "N",
                    "S",
                    "N",
                    "N",
                    "",
                    "",
                ],
            ],
        )

    def test_purchase_row(self):
        self.company.l10n_py_rg90_ire = True
        self._bill(
            [(1000000, self.purchase_10)],
            invoice_date_due=fields.Date.add(self.date, days=30),
            l10n_py_not_imputed=True,
        )
        _wizard, rows = self._export(file_format="csv", identifier="C0007")
        date = self.date.strftime("%d/%m/%Y")
        self.assertEqual(
            rows,
            [
                [
                    "2",
                    "11",
                    "80054321",
                    "Proveedor SA",
                    "109",
                    date,
                    "44444444",
                    "001-002-0000250",
                    "1100000",
                    "0",
                    "0",
                    "1100000",
                    "2",
                    "N",
                    "S",
                    "S",
                    "N",
                    "S",
                    "",
                    "",
                ],
            ],
        )

    def test_credit_notes_go_to_the_opposite_book(self):
        """La NC emitida va en Compras y la recibida en Ventas."""
        invoice = self._move(
            "out_invoice",
            [(1000000, self.sale_10)],
            partner_id=self.consumer.id,
        )
        invoice._reverse_moves(
            [
                {
                    "invoice_date": self.date,
                    "date": self.date,
                    "l10n_latam_document_type_id": self.env.ref(
                        "l10n_py_account.dc_py_nc"
                    ).id,
                }
            ]
        ).action_post()
        self._bill(
            [(100000, self.purchase_10)],
            number="001-001-0000009",
            move_type="in_refund",
            l10n_py_origin_number="001-001-0000008",
            l10n_py_origin_timbrado="55555555",
        )
        _wizard, rows = self._export()
        by_code = {(row[0], row[4]): row for row in rows}
        self.assertEqual(set(by_code), {("1", "109"), ("1", "110"), ("2", "110")})
        issued = by_code[("2", "110")]
        self.assertEqual(len(issued), 20)
        # la CI se informa sin puntos
        self.assertEqual(issued[1:3], ["12", "1234567"])
        self.assertEqual(issued[6], "22222222")
        self.assertEqual(issued[11], "1100000")
        self.assertEqual(issued[-2:], ["001-001-0000001", "11111111"])
        received = by_code[("1", "110")]
        self.assertEqual(len(received), 19)
        self.assertEqual(received[2], "80054321")
        self.assertEqual(received[-2:], ["001-001-0000008", "55555555"])

    def test_foreign_currency_in_guaranies(self):
        self._move(
            "out_invoice",
            [(100, self.sale_10)],
            currency_id=self.env.ref("base.USD").id,
            l10n_py_exchange_rate=7300,
        )
        _wizard, [row] = self._export()
        self.assertEqual(row[8:12], ["803000", "0", "0", "803000"])
        self.assertEqual(row[13], "S")

    def test_electronic_and_virtual_are_excluded(self):
        self.auth_invoice.l10n_py_document_medium = "electronic"
        self._move("out_invoice", [(1000000, self.sale_10)])
        self._bill([(1000, self.purchase_10)], l10n_py_supplier_medium="virtual")
        wizard = self._wizard()
        wizard.action_export_rg90()
        self.assertFalse(wizard.file_data)
        self.assertFalse(wizard.issues)
        self.assertIn("2 comprobantes electrónicos o virtuales", wizard.summary)

    def test_medium_comes_from_the_timbrado(self):
        bill = self._bill(
            [(1000, self.purchase_10)], post=False, l10n_py_supplier_medium=False
        )
        electronic = get_supplier_timbrado(
            self.env, self.supplier, "66666666", medium="electronic", date_to=False
        )
        bill.l10n_py_supplier_timbrado_id = electronic
        self.assertEqual(bill.l10n_py_supplier_medium, "electronic")
        electronic.medium = "virtual"
        self.assertEqual(bill.l10n_py_supplier_medium, "virtual")

    def test_total_only_and_import_clearance(self):
        self._bill(
            [(100000, self.purchase_10)],
            number="T-1",
            l10n_latam_document_type_id=self.env.ref("l10n_py_vat_book.dc_py_tm").id,
        )
        self._bill(
            [(100000, self.purchase_10)],
            number="26001IC04000123A",
            l10n_latam_document_type_id=self.env.ref("l10n_py_vat_book.dc_py_di").id,
            l10n_py_supplier_timbrado_id=False,
        )
        _wizard, rows = self._export()
        by_code = {row[4]: row for row in rows}
        self.assertEqual(by_code["112"][8:12], ["0", "0", "0", "110000"])
        self.assertEqual(by_code["107"][6:8], ["0", "26001IC04000123A"])
        self.assertEqual(by_code["107"][8:12], ["110000", "0", "0", "110000"])

    def test_issues_block_the_file(self):
        self._bill(
            [(100000, self.purchase_10)],
            number="123",
            l10n_py_supplier_timbrado_id=False,
            l10n_py_supplier_medium=False,
        )
        self._bill(
            [(100000, self.purchase_10)],
            number="001-001-0000010",
            partner_id=self.consumer.id,
        )
        self._bill(
            [(100000, self.purchase_10)],
            number="001-001-0000011",
            move_type="in_refund",
        )
        issues = self._issues()
        self.assertEqual(len(issues.splitlines()), 3)
        for text in (
            "falta el medio de emisión",
            "falta el timbrado de 8 dígitos",
            "no tiene el formato",
            "debe identificarse con RUC",
            "comprobante asociado",
        ):
            self.assertIn(text, issues)

    def test_unnamed_customer(self):
        unnamed = self.env["res.partner"].create(
            {"name": "Consumidor final", "l10n_py_doc_type": "5"}
        )
        self._move("out_invoice", [(1000, self.sale_10)], partner_id=unnamed.id)
        self.assertIn("ventas sin nombre", self._issues())
        self.company.l10n_py_rg90_unnamed_number = "X"
        _wizard, [row] = self._export()
        self.assertEqual(row[1:3], ["15", "X"])

    def test_split_by_row_limit(self):
        for _index in range(3):
            self._move("out_invoice", [(1000, self.sale_10)])
        wizard = self._wizard(identifier="V0009")
        with patch.object(wizard_module, "MAX_ROWS", 2):
            wizard.action_export_rg90()
        files = self._read_zip(base64.b64decode(wizard.file_data))
        period = self.date.strftime("%m%Y")
        self.assertEqual(
            set(files),
            {f"80000001_REG_{period}_V0009.zip", f"80000001_REG_{period}_V0010.zip"},
        )
        counts = [
            next(iter(self._read_zip(content).values())).count(b"\r\n")
            for _name, content in sorted(files.items())
        ]
        self.assertEqual(counts, [2, 1])

    def test_identifier_and_year(self):
        for vals in ({"identifier": "V-1"}, {"identifier": "ABC"}, {"year": "26"}):
            with self.assertRaises(ValidationError):
                self._wizard(**vals)
        with self.assertRaises(UserError):
            self._wizard(identifier="V9")._get_identifiers(2)

    def test_drafts_and_other_periods(self):
        self._move("out_invoice", [(1000, self.sale_10)], post=False)
        self._bill(
            [(1000, self.purchase_10)],
            invoice_date=fields.Date.subtract(self.date, months=1),
        )
        wizard = self._wizard()
        wizard.action_export_rg90()
        self.assertFalse(wizard.file_data)
        self.assertIn("1 facturas en borrador", wizard.summary)

    # ============== DATOS DE LA FACTURA ==============

    def test_supplier_medium_from_last_bill(self):
        self._bill([(1000, self.purchase_10)], l10n_py_supplier_medium="electronic")
        bill = self.env["account.move"].create(
            {"move_type": "in_invoice", "partner_id": self.supplier.id}
        )
        self.assertEqual(bill.l10n_py_supplier_medium, "electronic")

    def test_purchase_only_types_not_offered_in_sales(self):
        ticket = self.env.ref("l10n_py_vat_book.dc_py_tm")
        invoice = self._move("out_invoice", [(1000, self.sale_10)], post=False)
        bill = self._bill([(1000, self.purchase_10)], post=False)
        self.assertNotIn(ticket, invoice.l10n_latam_available_document_type_ids)
        self.assertIn(ticket, bill.l10n_latam_available_document_type_ids)
        self.assertEqual(
            invoice.l10n_latam_document_type_id,
            self.env.ref("l10n_py_account.dc_py_f"),
        )

    # ============== LIBROS ==============

    def test_books(self):
        self.auth_invoice.l10n_py_document_medium = "electronic"
        invoice = self._move(
            "out_invoice", [(1000000, self.sale_10), (200000, self.sale_5)]
        )
        cancelled = self._move("out_invoice", [(500000, self.sale_10)])
        cancelled.button_cancel()
        self._bill([(300000, self.purchase_10)])
        wizard = self._wizard()
        wizard.action_export_books()
        self.assertFalse(wizard.issues)
        book = openpyxl.load_workbook(io.BytesIO(base64.b64decode(wizard.file_data)))
        self.assertEqual(book.sheetnames, ["Ventas", "Compras"])
        sales = list(book["Ventas"].iter_rows(min_row=8, values_only=True))
        self.assertEqual(sales[0][5], "001-001-0000001")
        self.assertEqual(
            sales[0][8:15], (1310000, 0, 210000, 10000, 1100000, 100000, 1200000)
        )
        # el anulado figura en cero, para no cortar la numeración
        self.assertEqual(sales[1][5], "001-001-0000002")
        self.assertEqual(sales[1][8], 0)
        self.assertEqual(sales[1][18], "ANULADO")
        # los totales cierran con la contabilidad
        self.assertEqual(sales[2][7:9], ("TOTALES", invoice.amount_total))
        self.assertEqual(sales[2][11] + sales[2][13], invoice.amount_tax)
        purchases = list(book["Compras"].iter_rows(min_row=8, values_only=True))
        self.assertEqual(purchases[0][8], 330000)
