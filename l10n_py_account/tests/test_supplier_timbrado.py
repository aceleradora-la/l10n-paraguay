# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from contextlib import contextmanager

from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests import Form, new_test_user, tagged
from odoo.tools import mute_logger

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from .common import get_supplier_timbrado


@tagged("post_install", "-at_install", "post_install_l10n", "l10n_py")
class TestSupplierTimbrado(AccountTestInvoicingCommon):
    @classmethod
    @AccountTestInvoicingCommon.setup_country("py")
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.supplier, cls.other = cls.env["res.partner"].create(
            [{"name": "Proveedor", "is_company": True}, {"name": "Otro"}]
        )
        cls.timbrado = get_supplier_timbrado(
            cls.env,
            cls.supplier,
            "12345678",
            date_from="2026-01-01",
            date_to="2026-06-30",
        )
        cls.journal = cls.company_data["default_journal_purchase"]

    @contextmanager
    def _assertInvalid(self, message):
        """assertRaisesRegex no deshace lo que quedó a medio crear"""
        with (
            self.assertRaisesRegex(ValidationError, message),
            self.env.cr.savepoint(),
        ):
            yield

    def _bill(self, date="2026-06-30", **vals):
        return self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": self.supplier.id,
                "invoice_date": date,
                "l10n_py_supplier_timbrado_id": self.timbrado.id,
                "invoice_line_ids": [
                    Command.create({"name": "x", "price_unit": 100, "tax_ids": []})
                ],
                **vals,
            }
        )

    def test_valid_until_the_last_day(self):
        """Se compara la fecha de emisión: cargarla después no la invalida"""
        bill = self._bill()
        self.assertEqual(bill.l10n_py_supplier_timbrado, "12345678")

    def test_expired(self):
        with self._assertInvalid("venció el"):
            self._bill("2026-07-01")
        with self._assertInvalid("venció el"):
            self._bill("2026-07-01", move_type="in_refund")
        with self._assertInvalid("rige desde"):
            self._bill("2025-12-31")
        bill = self._bill()
        with self._assertInvalid("venció el"):
            bill.invoice_date = "2026-07-01"

    def test_expired_when_date_is_completed(self):
        """Sin fecha en el borrador, el control se hace al completarla"""
        bill = self._bill(False)
        with self._assertInvalid("venció el"):
            bill.invoice_date = "2026-07-01"

    def test_other_supplier(self):
        with self._assertInvalid("no de Otro"):
            self._bill(partner_id=self.other.id)

    def test_contact_of_the_supplier(self):
        contact = self.env["res.partner"].create(
            {"name": "Sucursal", "parent_id": self.supplier.id}
        )
        self.assertTrue(self._bill(partner_id=contact.id))

    def test_self_invoice_uses_own_timbrado(self):
        self_invoice = self.env.ref("l10n_py_account.dc_py_af").id
        own = get_supplier_timbrado(self.env, self.company.partner_id, "87654321")
        self.assertTrue(
            self._bill(
                l10n_latam_document_type_id=self_invoice,
                l10n_py_supplier_timbrado_id=own.id,
            )
        )
        with self._assertInvalid("El timbrado 12345678 es de"):
            self._bill(l10n_latam_document_type_id=self_invoice)

    def test_changing_dates_checks_moves(self):
        self._bill()
        with self._assertInvalid("venció el"):
            self.timbrado.date_to = "2026-06-29"
        self.timbrado.date_to = "2026-12-31"

    def test_timbrado_data(self):
        for wrong in ("1234567", "1234567A"):
            with self._assertInvalid("8 dígitos"):
                self.timbrado.name = wrong
        with self._assertInvalid("Indique el vencimiento"):
            self.timbrado.date_to = False
        with self._assertInvalid("anterior a su inicio"):
            self.timbrado.date_to = "2025-01-01"
        electronic = get_supplier_timbrado(
            self.env, self.supplier, "11112222", medium="electronic", date_to=False
        )
        self.assertTrue(self._bill(l10n_py_supplier_timbrado_id=electronic.id))
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError):
            self.timbrado.copy()

    def test_form(self):
        """Un usuario de facturación lo elige; al cambiar de proveedor se quita"""
        user = new_test_user(
            self.env,
            "facturacion_py",
            groups="account.group_account_invoice",
            company_id=self.company.id,
            company_ids=[Command.set(self.company.ids)],
        )
        form = Form(
            self.env["account.move"]
            .with_user(user)
            .with_context(default_move_type="in_invoice")
        )
        form.partner_id = self.supplier
        form.invoice_date = "2026-06-01"
        form.l10n_py_supplier_timbrado_id = self.timbrado
        self.assertEqual(form.l10n_py_timbrado_partner_id, self.supplier)
        form.partner_id = self.other
        self.assertFalse(form.l10n_py_supplier_timbrado_id)

    def test_shared_like_the_supplier(self):
        other_company = self.env["res.company"].create({"name": "Otra compañía"})
        user = new_test_user(
            self.env,
            "otra_py",
            groups="account.group_account_invoice",
            company_id=other_company.id,
            company_ids=[Command.set(other_company.ids)],
        )
        timbrados = self.env["l10n_py.supplier.timbrado"].with_user(user)
        domain = [("id", "=", self.timbrado.id)]
        self.assertTrue(timbrados.search(domain))
        self.supplier.company_id = self.company
        self.assertFalse(timbrados.search(domain))
