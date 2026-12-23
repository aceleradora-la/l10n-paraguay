# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import float_round

from odoo.addons.l10n_py_account.models.l10n_py_supplier_timbrado import DOCUMENT_MEDIUM

from .res_partner import SIFEN_TO_RG90

# Códigos de la tabla 4 de la especificación técnica de la RG 90
SELF_INVOICE = "101"
AIR_TICKET = "106"
IMPORT_CLEARANCE = "107"
INVOICE = "109"
NOTES = ("110", "111")
# Comprobantes de compra de los que solo se informa el total
TOTAL_ONLY = (SELF_INVOICE, "104", "105", "112")
WITHOUT_NUMBER = (AIR_TICKET, "112")

NUMBER_FORMAT = re.compile(r"\d{3}-\d{3}-\d{7}")
TIMBRADO_FORMAT = re.compile(r"\d{8}")


class AccountMove(models.Model):
    _inherit = "account.move"

    l10n_py_supplier_medium = fields.Selection(
        DOCUMENT_MEDIUM,
        string="Medio de Emisión",
        compute="_compute_l10n_py_supplier_medium",
        store=True,
        readonly=False,
        help="Los comprobantes electrónicos y virtuales no se incluyen en el "
        "archivo de la RG 90. Es el del timbrado; sin timbrado, se propone el del "
        "último comprobante del proveedor.",
    )
    l10n_py_not_imputed = fields.Boolean(
        string="No Imputa (parcial)",
        copy=False,
        help="Una parte del comprobante no se imputa a ninguna obligación "
        "(campo NO IMPUTA de la RG 90).",
    )
    l10n_py_origin_number = fields.Char(
        string="Comprobante Asociado",
        size=15,
        copy=False,
        help="Número (001-001-0000001) del comprobante que modifica la nota de "
        "crédito o débito, si no está cargado en Odoo.",
    )
    l10n_py_origin_timbrado = fields.Char(
        string="Timbrado del Comprobante Asociado", size=8, copy=False
    )
    l10n_py_rg90_code = fields.Char(
        related="l10n_latam_document_type_id.l10n_py_rg90_code"
    )

    @api.depends("partner_id", "move_type", "l10n_py_supplier_timbrado_id.medium")
    def _compute_l10n_py_supplier_medium(self):
        for move in self:
            timbrado = move.l10n_py_supplier_timbrado_id
            if timbrado and move.is_purchase_document():
                move.l10n_py_supplier_medium = timbrado.medium
                continue
            partner = move.partner_id.commercial_partner_id
            if (
                move.l10n_py_supplier_medium
                or not partner
                or not move.is_purchase_document()
                or move.company_id.country_id.code != "PY"
            ):
                move.l10n_py_supplier_medium = move.l10n_py_supplier_medium
                continue
            move.l10n_py_supplier_medium = self.search(
                [
                    ("commercial_partner_id", "=", partner.id),
                    ("company_id", "=", move.company_id.id),
                    ("move_type", "in", ("in_invoice", "in_refund")),
                    ("l10n_py_supplier_medium", "!=", False),
                    ("id", "!=", move._origin.id),
                ],
                order="invoice_date desc, id desc",
                limit=1,
            ).l10n_py_supplier_medium

    @api.constrains("l10n_py_origin_timbrado")
    def _check_l10n_py_origin_timbrado(self):
        for move in self:
            timbrado = move.l10n_py_origin_timbrado
            if timbrado and not TIMBRADO_FORMAT.fullmatch(timbrado):
                raise ValidationError(
                    self.env._("El timbrado asociado debe tener exactamente 8 dígitos.")
                )

    def _get_l10n_latam_documents_domain(self):
        domain = super()._get_l10n_latam_documents_domain()
        if (
            self.company_id.account_fiscal_country_id.code == "PY"
            and self.move_type in ("out_invoice", "out_refund")
        ):
            domain.append(("l10n_py_purchase_only", "=", False))
        return domain

    # ============== REGISTRO DE COMPROBANTES ==============

    def _l10n_py_book_type(self):
        """Libro al que va el comprobante: ``sale`` o ``purchase``.

        Según la guía de registro manual de Marangatu, las notas de crédito
        recibidas van en Ventas y las emitidas en Compras. La autofactura
        documenta una compra aunque la emita la propia empresa.
        """
        self.ensure_one()
        if self.l10n_py_rg90_code == SELF_INVOICE:
            return "purchase"
        return {
            "out_invoice": "sale",
            "in_refund": "sale",
            "in_invoice": "purchase",
            "out_refund": "purchase",
        }.get(self.move_type)

    def _l10n_py_get_medium(self):
        self.ensure_one()
        if self.is_purchase_document():
            return self.l10n_py_supplier_medium
        if "l10n_py_cdc" in self._fields and self.l10n_py_cdc:
            return "electronic"
        return self.l10n_py_authorization_id.l10n_py_document_medium

    def _l10n_py_get_timbrado(self):
        self.ensure_one()
        if self.is_purchase_document():
            return self.l10n_py_supplier_timbrado
        return self.l10n_py_authorization_id.name

    def _l10n_py_get_document_number(self):
        self.ensure_one()
        if self.is_purchase_document():
            return self.l10n_latam_document_number
        return self.l10n_py_full_invoice_number

    def _l10n_py_get_origin_document(self):
        """``(número, timbrado)`` del comprobante que modifica la nota."""
        self.ensure_one()
        origin = self.reversed_entry_id or self.debit_origin_id
        if origin:
            return (
                origin._l10n_py_get_document_number(),
                origin._l10n_py_get_timbrado(),
            )
        if self.l10n_py_origin_number or self.l10n_py_origin_timbrado:
            return self.l10n_py_origin_number, self.l10n_py_origin_timbrado
        if "l10n_py_associated_document_ids" in self._fields:
            # documento impreso cargado para la nota electrónica
            for doc in self.l10n_py_associated_document_ids:
                if doc.timbrado:
                    number = (
                        f"{doc.establishment}-{doc.expedition_point}-"
                        f"{doc.doc_number.zfill(7)}"
                    )
                    return number, doc.timbrado
        return False, False

    def _l10n_py_book_identification(self):
        """``(tipo, número, nombre)`` de la contraparte."""
        self.ensure_one()
        if (
            self.l10n_py_rg90_code == SELF_INVOICE
            and "l10n_py_afe_vendor_doc_number" in self._fields
            and self.l10n_py_afe_vendor_doc_number
        ):
            return (
                SIFEN_TO_RG90.get(self.l10n_py_afe_vendor_doc_type, False),
                self.l10n_py_afe_vendor_doc_number,
                self.l10n_py_afe_vendor_name,
            )
        partner = self.commercial_partner_id
        id_type, number = partner._l10n_py_rg90_identification()
        if id_type == "15":
            number = number or self.company_id.l10n_py_rg90_unnamed_number
        return id_type, number, partner.name

    def _l10n_py_book_values(self):
        """Datos del comprobante para los libros, con importes en guaraníes.

        Los gravados incluyen el IVA. El total es la suma de sus partes ya
        redondeadas, que es lo que controla Marangatu.
        """
        self.ensure_one()
        is_pyg = self.currency_id.name == "PYG"
        rate = 1.0 if is_pyg else self._l10n_py_get_exchange_rate()
        cancelled = self.state == "cancel"

        def convert(amount):
            if cancelled:
                return 0
            return int(float_round(amount * rate, precision_digits=0))

        amount_10 = convert(self.l10n_py_amount_subtotal_10)
        amount_5 = convert(self.l10n_py_amount_subtotal_5)
        exempt = convert(self.l10n_py_amount_exempt + self.l10n_py_amount_exonerated)
        id_type, id_number, name = self._l10n_py_book_identification()
        origin_number = origin_timbrado = False
        if self.l10n_py_rg90_code in NOTES:
            origin_number, origin_timbrado = self._l10n_py_get_origin_document()
        return {
            "book": self._l10n_py_book_type(),
            "code": self.l10n_py_rg90_code,
            "medium": self._l10n_py_get_medium(),
            "id_type": id_type,
            "id_number": id_number,
            "name": name,
            "date": self.invoice_date,
            "timbrado": self._l10n_py_get_timbrado(),
            "number": self._l10n_py_get_document_number(),
            "amount_10": amount_10,
            "amount_5": amount_5,
            "exempt": exempt,
            "vat_10": convert(self.l10n_py_amount_iva_10),
            "vat_5": convert(self.l10n_py_amount_iva_5),
            "total": amount_10 + amount_5 + exempt,
            "condition": "2" if self._l10n_py_is_credit() else "1",
            "foreign_currency": not is_pyg,
            "rate": rate,
            "origin_number": origin_number,
            "origin_timbrado": origin_timbrado,
            "cancelled": cancelled,
        }

    def _l10n_py_is_credit(self):
        self.ensure_one()
        if self.is_sale_document():
            # mismo criterio que el documento electrónico (l10n_py_edi_base)
            return bool(self.invoice_payment_term_id)
        return bool(
            self.invoice_date_due
            and self.invoice_date
            and self.invoice_date_due > self.invoice_date
        )
