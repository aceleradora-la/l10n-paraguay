# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import io
import re
import zipfile

import xlsxwriter
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..models.account_move import (
    IMPORT_CLEARANCE,
    INVOICE,
    NOTES,
    NUMBER_FORMAT,
    SELF_INVOICE,
    TIMBRADO_FORMAT,
    TOTAL_ONLY,
    WITHOUT_NUMBER,
)
from ..models.res_partner import ID_TYPES

# Especificación Técnica para Importación, versión 1 (06/2021)
MAX_ROWS = 5000
FIRST_DATE = fields.Date.to_date("2021-01-01")

BOOK_COLUMNS = [
    ("Tipo Identificación", 22),
    ("RUC / Identificación", 18),
    ("Nombre / Razón Social", 40),
    ("Tipo Comprobante", 28),
    ("Timbrado", 11),
    ("Número de Comprobante", 20),
    ("Condición", 11),
    ("Fecha de Emisión", 12),
    ("Importe Total", 16),
    ("Exenta", 16),
    ("Gravadas 5% (IVA incluido)", 16),
    ("IVA 5%", 14),
    ("Gravadas 10% (IVA incluido)", 16),
    ("IVA 10%", 14),
    ("Total sin IVA", 16),
    ("Medio de Emisión", 20),
    ("Moneda", 9),
    ("Tipo de Cambio", 12),
    ("Estado", 11),
]
AMOUNT_COLUMNS = range(8, 15)


class L10nPyVatBookWizard(models.TransientModel):
    _name = "l10n_py.vat.book.wizard"
    _description = "Libros de IVA y archivo RG 90"

    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        required=True,
        default=lambda self: self.env.company,
        domain="[('id', 'in', allowed_company_ids)]",
    )
    month = fields.Selection(
        [
            ("1", "Enero"),
            ("2", "Febrero"),
            ("3", "Marzo"),
            ("4", "Abril"),
            ("5", "Mayo"),
            ("6", "Junio"),
            ("7", "Julio"),
            ("8", "Agosto"),
            ("9", "Setiembre"),
            ("10", "Octubre"),
            ("11", "Noviembre"),
            ("12", "Diciembre"),
        ],
        string="Mes",
        required=True,
        default=lambda self: str(self._default_period().month),
    )
    year = fields.Char(
        string="Año",
        size=4,
        required=True,
        default=lambda self: str(self._default_period().year),
    )
    file_format = fields.Selection(
        [
            ("txt", "TXT (delimitado por tabulaciones)"),
            ("csv", "CSV (delimitado por punto y coma)"),
        ],
        string="Formato",
        required=True,
        default="txt",
    )
    identifier = fields.Char(
        string="Identificador",
        size=5,
        required=True,
        default="V0001",
        help="Hasta 5 letras y números, terminado en número. Debe cambiar en "
        "cada archivo que se importa en Marangatu.",
    )
    file_data = fields.Binary(string="Archivo", readonly=True, attachment=False)
    file_name = fields.Char(readonly=True)
    summary = fields.Text(string="Resultado", readonly=True)
    issues = fields.Text(string="Datos a Corregir", readonly=True)

    @api.model
    def _default_period(self):
        return fields.Date.context_today(self) - relativedelta(months=1)

    @api.constrains("year")
    def _check_year(self):
        for wizard in self:
            if not re.fullmatch(r"20\d\d", wizard.year or ""):
                raise ValidationError(self.env._("El año debe tener 4 dígitos."))

    @api.constrains("identifier")
    def _check_identifier(self):
        for wizard in self:
            if not re.fullmatch(r"[A-Za-z0-9]{0,4}[0-9]", wizard.identifier or ""):
                raise ValidationError(
                    self.env._(
                        "El identificador admite hasta 5 letras y números, y "
                        "debe terminar en número."
                    )
                )

    # ============== DATOS ==============

    def _get_period(self):
        self.ensure_one()
        date_from = fields.Date.to_date(f"{self.year}-{int(self.month):02d}-01")
        return date_from, date_from + relativedelta(months=1, days=-1)

    def _get_period_domain(self):
        date_from, date_to = self._get_period()
        return [
            ("company_id", "=", self.company_id.id),
            ("invoice_date", ">=", date_from),
            ("invoice_date", "<=", date_to),
            (
                "move_type",
                "in",
                ("out_invoice", "out_refund", "in_invoice", "in_refund"),
            ),
        ]

    def _get_moves(self, cancelled=False):
        """Comprobantes del período, por fecha de emisión.

        ``cancelled`` agrega los propios anulados que consumieron número.
        """
        domain = self._get_period_domain() + [
            ("l10n_latam_document_type_id.l10n_py_rg90_code", "!=", False),
        ]
        moves = self.env["account.move"].search(domain + [("state", "=", "posted")])
        if cancelled:
            moves |= self.env["account.move"].search(
                domain
                + [
                    ("state", "=", "cancel"),
                    ("move_type", "in", ("out_invoice", "out_refund")),
                    ("l10n_py_invoice_number", ">", 0),
                ]
            )
        return moves.sorted(
            lambda m: (m.invoice_date, m._l10n_py_get_document_number() or "", m.id)
        )

    def _get_company_ruc(self):
        ruc = self.company_id.partner_id.l10n_py_ruc
        if not ruc and "l10n_py_ruc" in self.company_id._fields:
            ruc = self.company_id.l10n_py_ruc
        if not ruc:
            raise UserError(
                self.env._(
                    "Falta el RUC de la compañía %s.", self.company_id.display_name
                )
            )
        return ruc

    def _get_left_out(self):
        """Avisos sobre facturas del período que no entran en los libros."""
        domain = self._get_period_domain()
        Move = self.env["account.move"]
        warnings = []
        drafts = Move.search_count(domain + [("state", "=", "draft")])
        if drafts:
            warnings.append(
                self.env._("%s facturas en borrador no se incluyen.", drafts)
            )
        untyped = Move.search_count(
            domain
            + [("state", "=", "posted"), ("l10n_latam_document_type_id", "=", False)]
        )
        if untyped:
            warnings.append(
                self.env._(
                    "%s facturas confirmadas sin tipo de documento no se incluyen "
                    "(diarios que no usan documentos).",
                    untyped,
                )
            )
        return warnings

    # ============== ARCHIVO RG 90 ==============

    def _get_move_issues(self, move, values):
        """Lo que Marangatu rechazaría de un comprobante."""
        issues = []
        code = values["code"]
        purchase = values["book"] == "purchase"
        id_type = values["id_type"]
        if not id_type:
            issues.append(
                self.env._(
                    "falta el tipo de identificación de %s", values["name"] or "-"
                )
            )
        elif not values["id_number"]:
            if id_type == "15":
                issues.append(
                    self.env._(
                        "falta la identificación de ventas sin nombre (pestaña RG "
                        "90 de la compañía)"
                    )
                )
            else:
                issues.append(
                    self.env._(
                        "falta el número de identificación de %s", values["name"] or "-"
                    )
                )
        elif len(self._clean(values["id_number"], number=True)) > 20:
            issues.append(self.env._("la identificación supera los 20 caracteres"))
        # Las notas emitidas a clientes sin RUC se informan en Compras
        if (
            purchase
            and move.is_purchase_document()
            and id_type
            and id_type != "11"
            and code not in (SELF_INVOICE, IMPORT_CLEARANCE)
        ):
            issues.append(self.env._("el proveedor debe identificarse con RUC"))
        if code != IMPORT_CLEARANCE:
            if not TIMBRADO_FORMAT.fullmatch(values["timbrado"] or ""):
                issues.append(self.env._("falta el timbrado de 8 dígitos"))
            if code not in WITHOUT_NUMBER and not NUMBER_FORMAT.fullmatch(
                values["number"] or ""
            ):
                issues.append(
                    self.env._("el número no tiene el formato 001-001-0000001")
                )
        if not values["rate"]:
            issues.append(self.env._("falta el tipo de cambio"))
        elif values["total"] <= 0:
            issues.append(self.env._("el total debe ser mayor a cero"))
        if min(values["amount_10"], values["amount_5"], values["exempt"]) < 0:
            issues.append(self.env._("tiene un importe negativo en una de las tasas"))
        if values["date"] < FIRST_DATE and values["condition"] != "2":
            issues.append(self.env._("es anterior al 01/01/2021 y no es a crédito"))
        if code in NOTES and not (
            NUMBER_FORMAT.fullmatch(values["origin_number"] or "")
            and TIMBRADO_FORMAT.fullmatch(values["origin_timbrado"] or "")
        ):
            issues.append(
                self.env._("falta el número o el timbrado del comprobante asociado")
            )
        return issues

    @api.model
    def _clean(self, value, number=False):
        """Quita los caracteres que romperían las columnas del archivo."""
        value = re.sub(r'[\s;"]+', " ", value or "").strip()
        return re.sub(r"[.\s]", "", value) if number else value

    def _get_rg90_row(self, move, values):
        """Campos en el orden de la especificación (19 ventas, 20 compras)."""
        company = self.company_id
        purchase = values["book"] == "purchase"
        code = values["code"]
        total_only = purchase and code in TOTAL_ONLY
        amounts = [
            0 if total_only else values[key]
            for key in ("amount_10", "amount_5", "exempt")
        ]
        row = [
            "2" if purchase else "1",
            values["id_type"],
            self._clean(values["id_number"], number=True),
            self._clean(values["name"])[:250],
            code,
            values["date"].strftime("%d/%m/%Y"),
            "0" if code == IMPORT_CLEARANCE else values["timbrado"],
            self._clean(values["number"])[:20],
            *amounts,
            values["total"],
            values["condition"] if code == INVOICE else "",
            "S" if values["foreign_currency"] else "N",
            "S" if company.l10n_py_rg90_vat else "N",
            "S" if company.l10n_py_rg90_ire else "N",
            "S" if company.l10n_py_rg90_irp else "N",
        ]
        if purchase:
            row.append("S" if move.l10n_py_not_imputed else "N")
        row += [values["origin_number"] or "", values["origin_timbrado"] or ""]
        return [str(value) for value in row]

    def _get_rg90_data(self):
        """``(filas, problemas, cantidad de electrónicos o virtuales)``."""
        rows, issues, excluded = [], [], 0
        for move in self._get_moves():
            values = move._l10n_py_book_values()
            if values["medium"] in ("electronic", "virtual"):
                excluded += 1
                continue
            move_issues = self._get_move_issues(move, values)
            if not values["medium"]:
                move_issues.insert(0, self.env._("falta el medio de emisión"))
            if move_issues:
                name = values["number"] or move.display_name
                partner = move.commercial_partner_id.name
                issues.append(f"{name} ({partner}): {'; '.join(move_issues)}.")
            else:
                rows.append(self._get_rg90_row(move, values))
        # ventas primero, como en la planilla modelo
        rows.sort(key=lambda row: row[0])
        return rows, issues, excluded

    def _get_identifiers(self, count):
        """Identificadores correlativos: V0001, V0002..."""
        prefix, number = re.fullmatch(r"(.*?)(\d+)", self.identifier).groups()
        last = int(number) + count - 1
        if len(str(last)) > len(number):
            raise UserError(
                self.env._(
                    "El identificador %s no alcanza para numerar los archivos.",
                    self.identifier,
                )
            )
        return [
            f"{prefix}{int(number) + index:0{len(number)}d}" for index in range(count)
        ]

    def action_export_rg90(self):
        self.ensure_one()
        ruc = self._get_company_ruc()
        company = self.company_id
        if not (
            company.l10n_py_rg90_vat
            or company.l10n_py_rg90_ire
            or company.l10n_py_rg90_irp
        ):
            raise UserError(
                self.env._(
                    "Indique en la compañía a qué obligaciones imputa (pestaña RG 90)."
                )
            )
        rows, issues, excluded = self._get_rg90_data()
        summary = []
        if excluded:
            summary.append(
                self.env._(
                    "%s comprobantes electrónicos o virtuales no van en el archivo: "
                    "se imputan en Marangatu.",
                    excluded,
                )
            )
        summary += self._get_left_out()
        vals = {"file_data": False, "file_name": False}
        if issues:
            summary.insert(
                0,
                self.env._(
                    "No se generó el archivo: hay %s comprobantes para corregir.",
                    len(issues),
                ),
            )
        elif not rows:
            summary.insert(0, self.env._("No hay comprobantes impresos para informar."))
        else:
            chunks = [rows[i : i + MAX_ROWS] for i in range(0, len(rows), MAX_ROWS)]
            files = [
                self._build_rg90_zip(ruc, identifier, chunk)
                for identifier, chunk in zip(
                    self._get_identifiers(len(chunks)), chunks, strict=True
                )
            ]
            if len(files) == 1:
                name, content = files[0]
            else:
                # Marangatu recibe los archivos de a uno: se entregan juntos
                name = f"{ruc}_RG90_{self._get_period_code()}.zip"
                content = self._zip(files)
            vals = {"file_data": base64.b64encode(content), "file_name": name}
            sales = sum(row[0] == "1" for row in rows)
            summary.insert(
                0,
                self.env._(
                    "%(sales)s registros de ventas y %(purchases)s de compras, en "
                    "%(files)s archivo(s).",
                    sales=sales,
                    purchases=len(rows) - sales,
                    files=len(files),
                ),
            )
        vals.update(summary="\n".join(summary), issues="\n".join(issues))
        self.write(vals)
        return self._reopen()

    def _get_period_code(self):
        return f"{int(self.month):02d}{self.year}"

    def _build_rg90_zip(self, ruc, identifier, rows):
        name = f"{ruc}_REG_{self._get_period_code()}_{identifier}"
        separator = "\t" if self.file_format == "txt" else ";"
        content = "".join(separator.join(row) + "\r\n" for row in rows)
        return f"{name}.zip", self._zip(
            [(f"{name}.{self.file_format}", content.encode())]
        )

    @api.model
    def _zip(self, files):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, content in files:
                archive.writestr(name, content)
        return buffer.getvalue()

    # ============== LIBROS DE IVA ==============

    def action_export_books(self):
        self.ensure_one()
        ruc = self._get_company_ruc()
        books = {"sale": [], "purchase": []}
        issues = []
        for move in self._get_moves(cancelled=True):
            values = move._l10n_py_book_values()
            books[values["book"]].append((move, values))
            if not values["rate"]:
                issues.append(
                    self.env._(
                        "%s: falta el tipo de cambio, figura en cero.",
                        move.display_name,
                    )
                )
        buffer = io.BytesIO()
        workbook = xlsxwriter.Workbook(buffer, {"in_memory": True})
        self._write_book(workbook, "Ventas", "LIBRO DE VENTAS", books["sale"])
        self._write_book(workbook, "Compras", "LIBRO DE COMPRAS", books["purchase"])
        workbook.close()
        summary = [
            self.env._(
                "%(sales)s comprobantes en Ventas y %(purchases)s en Compras.",
                sales=len(books["sale"]),
                purchases=len(books["purchase"]),
            )
        ] + self._get_left_out()
        self.write(
            {
                "file_data": base64.b64encode(buffer.getvalue()),
                "file_name": f"{ruc}_Libros_IVA_{self._get_period_code()}.xlsx",
                "summary": "\n".join(summary),
                "issues": "\n".join(issues),
            }
        )
        return self._reopen()

    def _get_book_row(self, move, values):
        media = dict(
            move._fields["l10n_py_supplier_medium"]._description_selection(self.env)
        )
        return [
            dict(ID_TYPES).get(values["id_type"], ""),
            values["id_number"] or "",
            values["name"] or "",
            move.l10n_latam_document_type_id.name,
            values["timbrado"] or "",
            values["number"] or "",
            "CRÉDITO" if values["condition"] == "2" else "CONTADO",
            values["date"],
            values["total"],
            values["exempt"],
            values["amount_5"],
            values["vat_5"],
            values["amount_10"],
            values["vat_10"],
            values["total"] - values["vat_5"] - values["vat_10"],
            media.get(values["medium"], ""),
            move.currency_id.name,
            values["rate"] if values["foreign_currency"] else "",
            "ANULADO" if values["cancelled"] else "",
        ]

    def _write_book(self, workbook, sheet_name, title, entries):
        sheet = workbook.add_worksheet(sheet_name)
        bold = workbook.add_format({"bold": True})
        header = workbook.add_format(
            {"bold": True, "border": 1, "text_wrap": True, "valign": "vcenter"}
        )
        date_format = workbook.add_format({"num_format": "dd/mm/yyyy"})
        amount = workbook.add_format({"num_format": "#,##0"})
        total = workbook.add_format({"num_format": "#,##0", "bold": True, "top": 1})
        partner = self.company_id.partner_id
        sheet.write_string(0, 0, title, bold)
        sheet.write_string(1, 0, "RUC:")
        sheet.write_string(1, 1, partner.vat or self._get_company_ruc())
        sheet.write_string(2, 0, "Razón social:")
        sheet.write_string(2, 1, self.company_id.name)
        sheet.write_string(3, 0, "Período:")
        sheet.write_string(3, 1, f"{int(self.month):02d}/{self.year}")
        sheet.write_string(4, 0, "Importes en guaraníes")
        first = 6
        for column, (label, width) in enumerate(BOOK_COLUMNS):
            sheet.set_column(column, column, width)
            sheet.write_string(first, column, label, header)
        sheet.freeze_panes(first + 1, 3)
        totals = dict.fromkeys(AMOUNT_COLUMNS, 0)
        line = first
        for line, (move, values) in enumerate(entries, start=first + 1):
            for column, value in enumerate(self._get_book_row(move, values)):
                if column in AMOUNT_COLUMNS:
                    totals[column] += value
                    sheet.write_number(line, column, value, amount)
                elif column == 7:
                    sheet.write_datetime(line, column, value, date_format)
                elif isinstance(value, float):
                    sheet.write_number(line, column, value)
                else:
                    # nunca como fórmula: son textos que cargó un usuario
                    sheet.write_string(line, column, value)
        if entries:
            sheet.autofilter(first, 0, line, len(BOOK_COLUMNS) - 1)
        sheet.write_string(line + 1, 7, "TOTALES", total)
        for column, value in totals.items():
            sheet.write_number(line + 1, column, value, total)

    # ============== ACCIONES ==============

    def action_view_moves(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._(
                "Comprobantes %(period)s", period=f"{self.month}/{self.year}"
            ),
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [("id", "in", self._get_moves(cancelled=True).ids)],
        }

    def _reopen(self):
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Libros de IVA y RG 90"),
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }
