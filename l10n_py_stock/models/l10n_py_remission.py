# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import calendar
import re
from datetime import datetime, timedelta, timezone

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import float_is_zero, formatLang

MAX_VEHICLES = 4
PY_TZ = timezone(timedelta(hours=-3))


class Remission(models.Model):
    """Nota de remisión de una operación de inventario.

    Cada registro es un documento emitido (o su borrador). La anulada queda
    guardada con su número y la operación puede tener otra nueva.
    """

    _name = "l10n_py.remission"
    _description = "Nota de Remisión (Paraguay)"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "issue_date desc, id desc"
    _check_company_auto = True

    name = fields.Char(string="Número", compute="_compute_name", store=True)
    state = fields.Selection(
        [("draft", "Borrador"), ("issued", "Emitida"), ("cancelled", "Anulada")],
        string="Estado",
        default="draft",
        required=True,
        readonly=True,
        copy=False,
        tracking=True,
    )
    picking_id = fields.Many2one(
        "stock.picking",
        string="Operación",
        required=True,
        readonly=True,
        index=True,
        ondelete="restrict",
        check_company=True,
    )
    company_id = fields.Many2one(related="picking_id.company_id", store=True)
    picking_type_id = fields.Many2one(related="picking_id.picking_type_id", store=True)
    picking_state = fields.Selection(related="picking_id.state")
    mode = fields.Selection(
        selection=lambda self: self.env["stock.picking.type"]
        ._fields["l10n_py_remission_mode"]
        ._description_selection(self.env),
        string="Modalidad",
        required=True,
        readonly=True,
    )
    authorization_id = fields.Many2one(
        "account.authorization",
        string="Timbrado",
        required=True,
        domain="[('l10n_latam_document_type_id.code', '=', '7'),"
        " ('company_id', '=', company_id)]",
        check_company=True,
        ondelete="restrict",
    )
    manual_number = fields.Integer(
        string="Número del papel",
        copy=False,
        help="Primer número del talonario puesto en la impresora. Complételo solo si "
        "no coincide con el que sigue en Odoo.",
    )
    number_first = fields.Integer(string="Primer número", readonly=True, copy=False)
    number_last = fields.Integer(string="Último número", readonly=True, copy=False)
    issue_date = fields.Datetime(string="Fecha de emisión", readonly=True, copy=False)
    goods = fields.Json(
        copy=False, help="Mercadería tal como salió impresa, congelada al emitir."
    )
    cancel_reason = fields.Char(string="Motivo de anulación", readonly=True, copy=False)

    # Traslado
    motive = fields.Selection(
        [
            ("1", "Traslado por venta"),
            ("2", "Traslado por consignación"),
            ("3", "Traslado por exportación"),
            ("4", "Traslado por compra"),
            ("5", "Importación"),
            ("6", "Traslado por devolución"),
            ("7", "Traslado entre locales de la empresa"),
            ("8", "Traslado de bienes por transformación"),
            ("9", "Traslado de bienes para reparación"),
            ("10", "Traslado por emisor móvil"),
            ("11", "Exhibición o demostración"),
            ("12", "Participación en ferias"),
            ("13", "Traslado de encomienda"),
            ("14", "Decomiso"),
            ("99", "Otro"),
        ],
        string="Motivo",
        default="1",
        required=True,
        tracking=True,
    )
    motive_description = fields.Char(string="Descripción del motivo", size=60)
    responsible = fields.Selection(
        [
            ("1", "Emisor de la factura"),
            ("2", "Poseedor de la factura y bienes"),
            ("3", "Empresa transportista"),
            ("4", "Despachante de aduanas"),
            ("5", "Agente de transporte o intermediario"),
        ],
        string="Responsable de la emisión",
        default="1",
        required=True,
    )
    invoice_ids = fields.Many2many(
        "account.move",
        "l10n_py_remission_account_move_rel",
        "remission_id",
        "move_id",
        string="Facturas",
        domain="[('move_type', '=', 'out_invoice'), ('state', '=', 'posted'),"
        " ('company_id', '=', company_id)]",
        groups="account.group_account_invoice,account.group_account_readonly",
    )
    invoice_names = fields.Char(
        string="Facturas asociadas",
        compute="_compute_invoice_names",
        compute_sudo=True,
    )
    estimated_invoice_date = fields.Date(
        string="Fecha estimada de facturación",
        help="Para traslados por venta sin factura: a más tardar, el último día del "
        "mes del traslado.",
    )
    import_clearance_number = fields.Char(string="Despacho de importación", size=16)
    partner_id = fields.Many2one(
        "res.partner", string="Destinatario", required=True, tracking=True
    )
    departure_partner_id = fields.Many2one(
        "res.partner", string="Punto de partida", required=True
    )
    delivery_partner_id = fields.Many2one(
        "res.partner", string="Punto de llegada", required=True
    )
    kilometers = fields.Integer(string="Kilómetros estimados")
    date_start = fields.Date(
        string="Inicio del traslado",
        default=lambda self: self._today(),
        copy=False,
    )
    date_end = fields.Date(
        string="Fin estimado del traslado",
        default=lambda self: self._today(),
        copy=False,
    )

    # Transporte
    transport_mode = fields.Selection(
        [
            ("1", "Terrestre"),
            ("2", "Fluvial"),
            ("3", "Aéreo"),
            ("4", "Multimodal"),
        ],
        string="Modalidad de transporte",
        default="1",
        required=True,
    )
    transport_type = fields.Selection(
        [("1", "Propio"), ("2", "Tercero")],
        string="Tipo de transporte",
        default="1",
        required=True,
    )
    freight_payer = fields.Selection(
        [
            ("1", "Emisor de la factura"),
            ("2", "Receptor de la factura"),
            ("3", "Tercero"),
            ("4", "Agente intermediario del transporte"),
            ("5", "Transporte propio"),
        ],
        string="Responsable del flete",
        compute="_compute_freight_payer",
        store=True,
        readonly=False,
    )
    carrier_id = fields.Many2one("res.partner", string="Empresa transportista")
    vehicle_ids = fields.Many2many(
        "l10n_py.vehicle",
        string="Vehículos",
        check_company=True,
        help="Tracto, remolque y semirremolque van por separado (hasta 4).",
    )
    flight_number = fields.Char(string="Número de vuelo", size=6)
    driver_id = fields.Many2one("res.partner", string="Chofer")
    currency_id = fields.Many2one(related="company_id.currency_id")
    freight_amount = fields.Monetary(string="Precio del flete")
    freight_tax_amount = fields.Monetary(string="IVA del flete")
    freight_invoice = fields.Char(string="Factura del flete")

    # Condiciones de la carga
    cold_chain = fields.Boolean(string="Mercaderías con cadena de frío")
    dangerous_goods = fields.Boolean(string="Carga peligrosa")
    tolerance = fields.Char(string="Tolerancia o merma", size=60)
    note = fields.Text(string="Observaciones")

    # ------------------------------------------------------------------
    # Cálculos
    # ------------------------------------------------------------------

    @api.depends(
        "number_first",
        "number_last",
        "authorization_id.establishment",
        "authorization_id.expedition_point",
    )
    def _compute_name(self):
        for remission in self:
            if not remission.number_first:
                remission.name = self.env._("Borrador")
                continue
            name = remission._format_number(remission.number_first)
            if remission.number_last > remission.number_first:
                name = self.env._(
                    "%(first)s a %(last)s",
                    first=name,
                    last=f"{remission.number_last:07d}",
                )
            remission.name = name

    @api.depends("invoice_ids.name")
    def _compute_invoice_names(self):
        for remission in self:
            remission.invoice_names = ", ".join(
                name for name in remission.invoice_ids.mapped("name") if name
            )

    @api.depends("transport_type")
    def _compute_freight_payer(self):
        for remission in self:
            if remission.transport_type == "1":
                remission.freight_payer = "5"
            elif remission.freight_payer in (False, "5"):
                remission.freight_payer = "1"

    @api.onchange("vehicle_ids")
    def _onchange_vehicle_ids(self):
        carrier = self.vehicle_ids.carrier_id[:1]
        if carrier:
            self.transport_type = "2"
            self.carrier_id = carrier
        if not self.driver_id:
            self.driver_id = self.vehicle_ids.driver_id[:1]

    # ------------------------------------------------------------------
    # Datos iniciales desde la operación
    # ------------------------------------------------------------------

    @api.model
    def _now(self):
        """Hora de Paraguay, sin zona."""
        return datetime.now(PY_TZ).replace(tzinfo=None)

    @api.model
    def _today(self):
        return self._now().date()

    @api.model
    def _prepare_from_picking(self, picking):
        picking_type = picking.picking_type_id
        if not picking_type.l10n_py_remission_mode:
            raise UserError(
                self.env._(
                    "El tipo de operación %s no emite notas de remisión.",
                    picking_type.display_name,
                )
            )
        company_partner = picking.company_id.partner_id
        warehouse = picking_type.warehouse_id
        source = (picking.location_id.warehouse_id or warehouse).partner_id
        target = (picking.location_dest_id.warehouse_id or warehouse).partner_id
        other = picking.partner_id
        code = picking_type.code
        if code == "incoming":
            partner = company_partner
            departure, delivery = other, target or company_partner
        elif code == "outgoing" and other:
            partner = other.commercial_partner_id
            departure, delivery = source or company_partner, other
        else:
            partner = company_partner
            departure, delivery = (
                source or company_partner,
                target or other or company_partner,
            )
        motive = self._default_motive(picking, partner)
        today = self._today()
        invoices = self._find_invoices(picking)
        vehicle = picking_type.l10n_py_remission_vehicle_id
        carrier = vehicle.carrier_id
        previous = self.search(
            [
                ("departure_partner_id", "=", departure.id),
                ("delivery_partner_id", "=", delivery.id),
                ("company_id", "=", picking.company_id.id),
                ("kilometers", ">", 0),
            ],
            limit=1,
        )
        last_day = calendar.monthrange(today.year, today.month)[1]
        return {
            "picking_id": picking.id,
            "mode": picking_type.l10n_py_remission_mode,
            "authorization_id": picking_type.l10n_py_remission_authorization_id.id,
            "motive": motive,
            "partner_id": (partner or company_partner).id,
            "departure_partner_id": (departure or company_partner).id,
            "delivery_partner_id": (delivery or company_partner).id,
            "kilometers": previous.kilometers,
            "invoice_ids": [Command.set(invoices.ids)],
            "estimated_invoice_date": (
                today.replace(day=last_day) if motive == "1" and not invoices else False
            ),
            "vehicle_ids": [Command.set(vehicle.ids)],
            "driver_id": vehicle.driver_id.id,
            "transport_type": "2" if carrier else "1",
            "carrier_id": carrier.id,
        }

    @api.model
    def _default_motive(self, picking, partner):
        code = picking.picking_type_id.code
        returned = any(picking.move_ids.mapped("origin_returned_move_id"))
        if partner == picking.company_id.partner_id and code != "incoming":
            return "7"
        if returned:
            return "6"
        if code == "incoming":
            return "4"
        if partner.country_id and partner.country_id.code != "PY":
            return "3"
        return "1"

    @api.model
    def _find_invoices(self, picking):
        return (
            picking.sudo()
            .sale_id.invoice_ids.filtered(
                lambda move: move.move_type == "out_invoice" and move.state == "posted"
            )
            .sorted("id")
        )

    # ------------------------------------------------------------------
    # Mercadería
    # ------------------------------------------------------------------

    def _prepare_goods(self):
        """Un renglón por movimiento, con sus lotes o series."""
        self.ensure_one()
        goods = []
        for move in self.picking_id.move_ids:
            if move.state == "cancel" or float_is_zero(
                move.quantity, precision_rounding=move.product_uom.rounding
            ):
                continue
            product = move.product_id
            lots = {}
            for line in move.move_line_ids:
                name = line.lot_id.name or line.lot_name
                if name:
                    lots[name] = lots.get(name, 0.0) + line.quantity_product_uom
            # Odoo antepone "[CÓDIGO] " a la descripción; el código va aparte
            description = re.sub(
                r"^\[[^\]]*\]\s*",
                "",
                " ".join((move.description_picking or product.name or "").split()),
            )
            goods.append(
                {
                    "product_id": product.id,
                    "code": product.default_code or "",
                    "name": description or product.name,
                    "uom": move.product_uom.name,
                    "quantity": move.quantity,
                    # en la unidad del producto, como los lotes
                    "base_quantity": move.product_uom._compute_quantity(
                        move.quantity, product.uom_id
                    ),
                    "tracking": product.tracking,
                    "lots": [
                        {"name": name, "quantity": quantity}
                        for name, quantity in lots.items()
                    ],
                }
            )
        return goods

    def _get_goods(self):
        """La mercadería congelada al emitir; en borrador, la de la operación."""
        self.ensure_one()
        return self.goods or self._prepare_goods()

    def _get_goods_rows(self):
        """Renglones a imprimir: la mercadería y, debajo, sus series o lotes."""
        rows = []
        for item in self._get_goods():
            code = f"[{item['code']}] " if item["code"] else ""
            rows.append(
                {
                    "quantity": self._format_quantity(item["quantity"]),
                    "uom": item["uom"],
                    "name": f"{code}{item['name']}",
                }
            )
            rows.extend(
                {"quantity": "", "uom": "", "name": text}
                for text in self._format_lots(item)
            )
        return rows

    def _format_quantity(self, quantity):
        text = formatLang(self.env, quantity, digits=2)
        return formatLang(self.env, quantity, digits=0) if quantity % 1 == 0 else text

    def _format_lots(self, item, width=75):
        """Series o lotes en renglones de hasta ``width`` caracteres."""
        if not item["lots"]:
            return []
        serial = item.get("tracking") == "serial"
        texts = [
            lot["name"]
            if serial
            else f"{lot['name']} ({self._format_quantity(lot['quantity'])})"
            for lot in item["lots"]
        ]
        rows = [self.env._("Series:") if serial else self.env._("Lotes:")]
        for text in texts:
            if len(rows[-1]) + len(text) + 2 > width:
                rows.append("")
            separator = "" if not rows[-1] else " "
            rows[-1] += f"{separator}{text},"
        rows[-1] = rows[-1].rstrip(",")
        return rows

    # ------------------------------------------------------------------
    # Emisión
    # ------------------------------------------------------------------

    def _format_number(self, number):
        auth = self.authorization_id
        return f"{auth.establishment}-{auth.expedition_point}-{number:07d}"

    @api.model
    def _last_used_number(self, auth):
        """Último número consumido por remisiones del timbrado (0 si no hay)."""
        self.flush_model(["authorization_id", "number_last"])
        self.env.cr.execute(
            "SELECT COALESCE(MAX(number_last), 0) FROM l10n_py_remission "
            "WHERE authorization_id = %s",
            (auth.id,),
        )
        return self.env.cr.fetchone()[0]

    def _address_errors(self, partner, label):
        errors = []
        if not partner.street:
            errors.append(self.env._("%s: falta la dirección.", label))
        if partner.country_id.code in (False, "PY") and not (
            partner.city_id or partner.city
        ):
            errors.append(self.env._("%s: falta la ciudad.", label))
        if partner.country_id.code in (False, "PY") and not partner.state_id:
            errors.append(self.env._("%s: falta el departamento.", label))
        return errors

    def _get_issue_errors(self):
        """Datos que exige la RG 41/2014 y que no están cargados."""
        self.ensure_one()
        errors = []
        if not self._prepare_goods():
            errors.append(
                self.env._("La operación no tiene mercadería para trasladar.")
            )
        if self.motive == "99" and len(self.motive_description or "") < 5:
            errors.append(
                self.env._("Describa el motivo del traslado (al menos 5 letras).")
            )
        if not 1 <= self.kilometers <= 99999:
            errors.append(self.env._("Indique los kilómetros estimados (1 a 99999)."))
        if not self.date_start or not self.date_end:
            errors.append(
                self.env._("Indique las fechas de inicio y fin del traslado.")
            )
        elif self.date_end < self.date_start:
            errors.append(self.env._("El traslado no puede terminar antes de empezar."))
        if (
            self.motive == "1"
            and not self.sudo().invoice_ids
            and not self.estimated_invoice_date
        ):
            errors.append(
                self.env._("Traslado por venta sin factura: indique la fecha estimada.")
            )
        if self.motive == "5" and not self.import_clearance_number:
            errors.append(self.env._("Indique el número de despacho de importación."))
        if not self.partner_id.vat and not self.partner_id.l10n_py_doc_number:
            errors.append(self.env._("El destinatario no tiene RUC ni documento."))
        errors += self._address_errors(
            self.departure_partner_id, self.env._("Punto de partida")
        )
        errors += self._address_errors(
            self.delivery_partner_id, self.env._("Punto de llegada")
        )
        return errors + self._get_transport_errors()

    def _get_transport_errors(self):
        errors = []
        if not self.vehicle_ids:
            errors.append(self.env._("Indique el vehículo."))
        elif len(self.vehicle_ids) > MAX_VEHICLES:
            errors.append(self.env._("Se admiten hasta %s vehículos.", MAX_VEHICLES))
        if not self.driver_id:
            errors.append(self.env._("Indique el chofer."))
        else:
            if not self.driver_id.vat and not self.driver_id.l10n_py_doc_number:
                errors.append(self.env._("El chofer no tiene documento."))
            if not self.driver_id.street:
                errors.append(self.env._("El chofer no tiene dirección."))
        if self.transport_type == "2":
            if not self.carrier_id:
                errors.append(self.env._("Indique la empresa transportista."))
            elif not self.carrier_id.vat or not self.carrier_id.street:
                errors.append(
                    self.env._("El transportista debe tener RUC y dirección.")
                )
        return errors

    def _check_can_issue(self):
        self.ensure_one()
        if self.state != "draft":
            raise UserError(self.env._("La nota de remisión ya fue emitida."))
        others = self.picking_id.l10n_py_remission_ids - self
        if others.filtered(lambda remission: remission.state == "issued"):
            raise UserError(
                self.env._(
                    "La operación ya tiene una nota de remisión vigente: anúlela antes."
                )
            )
        # Al recibir, el traslado ocurre antes de validar la operación.
        ready = ("done",)
        if self.picking_type_id.code == "incoming":
            ready = ("assigned", "done")
        if self.picking_id.state not in ready:
            raise UserError(
                self.env._("Valide la operación antes de emitir la nota de remisión.")
            )
        if self.motive == "1" and not self.sudo().invoice_ids:
            self.sudo().invoice_ids = self._find_invoices(self.picking_id)
        errors = self._get_issue_errors()
        if errors:
            raise UserError(
                self.env._("Complete la nota de remisión:")
                + "\n"
                + "\n".join(f"- {error}" for error in errors)
            )

    def _get_sheets(self):
        """Renglones de cada hoja preimpresa. Cada hoja consume un número."""
        self.ensure_one()
        size = max(1, self.picking_type_id.l10n_py_remission_lines_per_sheet)
        rows = self._get_goods_rows()
        return [rows[i : i + size] for i in range(0, len(rows), size)] or [[]]

    def _assign_number(self):
        """Toma del timbrado un número, o uno por hoja si es preimpresa."""
        self.ensure_one()
        auth = self.authorization_id.sudo()
        if auth.l10n_latam_document_type_id.code != "7":
            raise UserError(
                self.env._("El timbrado %s no es de notas de remisión.", auth.name)
            )
        auth.check_validity()
        # Bloquea el timbrado, así que va también cuando el número es manual.
        first = self.env["account.move"].sudo()._l10n_py_next_invoice_number(auth)
        count = 1
        if self.mode == "preprinted":
            count = len(self._get_sheets())
            first = self.manual_number or first
        last = first + count - 1
        for number in range(first, last + 1):
            auth.check_number_available(number)
        self.write({"number_first": first, "number_last": last})

    def action_issue(self):
        self.ensure_one()
        self._check_can_issue()
        self.goods = self._prepare_goods()
        self._assign_number()
        self.write({"state": "issued", "issue_date": fields.Datetime.now()})
        return self._after_issue()

    def _after_issue(self):
        """Lo que sigue a numerar: en papel, imprimir."""
        return self.action_print()

    def action_print(self):
        self.ensure_one()
        if self.state == "draft":
            raise UserError(
                self.env._("Emita la nota de remisión antes de imprimirla.")
            )
        return self._get_report().report_action(self, config=False)

    def _get_report(self):
        name = "preprinted" if self.mode == "preprinted" else "autoprinted"
        return self.env.ref(f"l10n_py_stock.action_report_remission_{name}")

    def action_cancel(self):
        self.ensure_one()
        if self.state != "issued":
            raise UserError(self.env._("Solo se anulan notas de remisión emitidas."))
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Anular nota de remisión"),
            "res_model": "l10n_py.remission.cancel",
            "view_mode": "form",
            "target": "new",
            "context": {"default_remission_id": self.id},
        }

    def _cancel(self, reason):
        """Anula conservando el número, que no se vuelve a usar."""
        self.ensure_one()
        if self.state != "issued":
            raise UserError(self.env._("Solo se anulan notas de remisión emitidas."))
        self.write({"state": "cancelled", "cancel_reason": reason})
        self.message_post(body=self.env._("Anulada: %s", reason))

    @api.ondelete(at_uninstall=False)
    def _unlink_only_draft(self):
        if self.filtered(lambda rem: rem.state != "draft" or rem.number_first):
            raise UserError(
                self.env._(
                    "Una nota de remisión numerada no se elimina: debe anularse."
                )
            )

    # ------------------------------------------------------------------
    # Impresión
    # ------------------------------------------------------------------

    def _get_copies(self):
        """Destino de cada ejemplar (RG 41/2014, art. 1)."""
        self.ensure_one()
        copies = [
            self.env._("Original: Destinatario de las mercaderías"),
            self.env._("1ª copia: Copia para el remitente de las mercaderías"),
            self.env._("2ª copia: Copia para la Administración Tributaria"),
        ]
        if self.transport_type == "2":
            copies.append(self.env._("3ª copia: Copia para el transportista"))
        return copies

    def _get_selection_label(self, field):
        self.ensure_one()
        return dict(self._fields[field]._description_selection(self.env)).get(
            self[field], ""
        )

    def _get_motive_label(self):
        return (
            self.motive_description
            if self.motive == "99"
            else self._get_selection_label("motive")
        )

    def _get_carrier(self):
        """Quién transporta: la empresa o el tercero."""
        return (
            self.carrier_id
            if self.transport_type == "2"
            else self.company_id.partner_id
        )

    @api.model
    def _format_address(self, partner):
        return ", ".join(
            part
            for part in (
                partner.street,
                partner.street2,
                partner.city_id.name or partner.city,
                partner.state_id.name,
                partner.country_id.name if partner.country_id.code != "PY" else "",
            )
            if part
        )

    @api.model
    def _get_document_number(self, partner):
        return partner.vat or partner.l10n_py_doc_number or ""

    def _get_local_issue_date(self):
        self.ensure_one()
        return (self.issue_date - timedelta(hours=3)).date()

    def _get_cargo_legends(self):
        legends = []
        if self.cold_chain:
            legends.append(self.env._("Mercaderías con cadena de Frío"))
        if self.dangerous_goods:
            legends.append(self.env._("Carga Peligrosa"))
        if self.motive == "10":
            legends.append(self.env._("Emisor Móvil"))
        return legends
