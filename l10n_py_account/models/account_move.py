# l10n_py_account/models/account_move.py

from num2words import num2words

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_round, format_date


class AccountMove(models.Model):
    _inherit = "account.move"

    @api.constrains("state", "l10n_latam_document_type_id")
    def _check_l10n_latam_documents(self):
        """Pular validação de documento LATAM durante instalação de módulos.

        As invoices demo do account padrão são postadas pelo try_loading sem
        document number, causando ValidationError. Isso é comportamento
        esperado em todas as localizações LATAM — pulamos durante instalação.
        """
        if not self.env.registry.ready:
            return
        return super()._check_l10n_latam_documents()

    # ============== CAMPOS CONTABILIDAD PARAGUAY ==============

    l10n_py_authorization_id = fields.Many2one(
        "account.authorization",
        string="Timbrado",
        domain=(
            "[('company_id', '=', company_id), "
            "('active', '=', True), "
            "('state', '!=', 'expired')]"
        ),
        # No se copia: una nota de crédito creada por reversión necesita el
        # timbrado de su propio tipo de documento (se resuelve al confirmar).
        copy=False,
        help="Timbrado utilizado para esta factura",
    )

    l10n_py_invoice_number = fields.Integer(
        string="Número de Factura",
        copy=False,
        help="Número de factura según timbrado autorizado",
    )

    l10n_py_full_invoice_number = fields.Char(
        string="Número Completo",
        compute="_compute_l10n_py_full_invoice_number",
        store=True,
        help="Número completo de factura (formato: 001-001-0000001)",
    )

    l10n_py_supplier_timbrado_id = fields.Many2one(
        "l10n_py.supplier.timbrado",
        string="Timbrado del Proveedor",
        copy=False,
        index="btree_not_null",
        ondelete="restrict",
        help="Timbrado del comprobante recibido. Se ofrecen los del proveedor "
        "vigentes a la fecha de la factura.",
    )
    l10n_py_supplier_timbrado = fields.Char(
        related="l10n_py_supplier_timbrado_id.name",
        string="Número de Timbrado del Proveedor",
        store=True,
    )
    l10n_py_timbrado_partner_id = fields.Many2one(
        "res.partner",
        string="Titular del Timbrado",
        compute="_compute_l10n_py_timbrado_partner_id",
    )

    # ============== CAMPOS IVA BREAKDOWN (SIFEN) ==============

    l10n_py_amount_subtotal_10 = fields.Monetary(
        string="Total Gravado 10% (F005)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Subtotal gravado 10% — valor con impuesto incluido (SIFEN F005)",
    )

    l10n_py_amount_iva_10 = fields.Monetary(
        string="Liquidación IVA 10% (F016)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Liquidación IVA 10% (SIFEN F016)",
    )

    l10n_py_amount_subtotal_5 = fields.Monetary(
        string="Total Gravado 5% (F004)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Subtotal gravado 5% — valor con impuesto incluido (SIFEN F004)",
    )

    l10n_py_amount_iva_5 = fields.Monetary(
        string="Liquidación IVA 5% (F015)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Liquidación IVA 5% (SIFEN F015)",
    )

    l10n_py_amount_exempt = fields.Monetary(
        string="Total Exento (F002)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Subtotal exento/no gravado (SIFEN F002 dSubExe)",
    )

    l10n_py_amount_exonerated = fields.Monetary(
        string="Total Exonerado (F003)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Subtotal exonerado, Art. 83 Ley 125/91 (SIFEN F003 dSubExo)",
    )

    l10n_py_amount_discount = fields.Monetary(
        string="Total Descuento (F033)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Suma de descuentos por ítem (SIFEN dTotDesc)",
    )

    l10n_py_amount_rounding = fields.Monetary(
        string="Redondeo (F034)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Diferencia por redondeo de la moneda (SIFEN dRedon). En guaraníes "
        "todos los importes son enteros, por lo que normalmente es 0.",
    )

    l10n_py_amount_iva_total = fields.Monetary(
        string="Total IVA (F014)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Total liquidación IVA (SIFEN F014)",
    )

    l10n_py_base_10 = fields.Monetary(
        string="Base Gravada 10% (F019)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Base gravada neta 10% sin IVA (SIFEN F019)",
    )

    l10n_py_base_5 = fields.Monetary(
        string="Base Gravada 5% (F018)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Base gravada neta 5% sin IVA (SIFEN F018)",
    )

    l10n_py_base_total = fields.Monetary(
        string="Total Base Gravada (F020)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Total base gravada (SIFEN F020 = F018 + F019)",
    )

    l10n_py_total_operation = fields.Monetary(
        string="Total Operación (F008)",
        compute="_compute_l10n_py_iva",
        store=True,
        currency_field="currency_id",
        help="Total de la operación (SIFEN F008 = F003 + F004 + F005)",
    )

    # ============== CAMPOS TIPO DE CAMBIO PYG ==============

    l10n_py_exchange_rate = fields.Float(
        string="Tipo de Cambio",
        digits=(16, 4),
        help="Tipo de cambio a guaraníes (PYG) para facturación en moneda "
        "extranjera. Vacío: se usa la cotización cargada en Odoo.",
    )

    l10n_py_pyg_currency_id = fields.Many2one(
        "res.currency",
        string="Guaraní",
        compute="_compute_l10n_py_pyg_currency_id",
    )

    l10n_py_amount_total_pyg = fields.Monetary(
        string="Total en Guaraníes (F023)",
        compute="_compute_l10n_py_total_pyg",
        store=True,
        currency_field="l10n_py_pyg_currency_id",
        help="Total de la operación en guaraníes (SIFEN F023)",
    )

    l10n_py_amount_total_words = fields.Char(
        string="Total en Letras",
        compute="_compute_l10n_py_amount_total_words",
    )

    _l10n_py_invoice_unique = models.Constraint(
        "unique(l10n_py_authorization_id, l10n_py_invoice_number)",
        "El número de factura debe ser único por timbrado.",
    )

    # ============== VIEWS ==============

    @api.model
    def _l10n_py_is_active(self):
        """¿Hay alguna compañía paraguaya entre las seleccionadas?"""
        return "PY" in self.env.companies.account_fiscal_country_id.mapped("code")

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type="form", **options):
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return key + (self._l10n_py_is_active(),)

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        """En las listas no hay un registro del cual tomar el país: las columnas
        paraguayas se ocultan si no hay ninguna compañía de Paraguay activa."""
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "list" and not self._l10n_py_is_active():
            for node in arch.xpath("//field[starts-with(@name, 'l10n_py_')]"):
                node.set("column_invisible", "1")
        return arch, view

    # ============== ACTION METHODS ==============

    def _post(self, soft=True):
        """Numeración secuencial al confirmar. Se engancha en ``_post`` (no en
        ``action_post``) para cubrir también las facturas generadas por código,
        p. ej. las del Punto de Venta."""
        for move in self:
            if (
                move.move_type in ("out_invoice", "out_refund")
                and move.company_id.country_id.code == "PY"
                and move.journal_id.l10n_latam_use_documents
                and move.l10n_latam_document_type_id
            ):
                if not move.l10n_py_authorization_id:
                    move.l10n_py_authorization_id = move._l10n_py_find_authorization()
                if not move.l10n_py_authorization_id:
                    if not self.env.registry.ready:
                        # Pular durante instalação/demo (invoices genéricas
                        # criadas pelo account.chart.template.try_loading)
                        continue
                    raise UserError(
                        _(
                            "Debe seleccionar un timbrado para confirmar "
                            "una factura de venta."
                        )
                    )
                if not move.l10n_py_invoice_number:
                    auth = move.l10n_py_authorization_id
                    auth.check_validity()
                    next_num = move._l10n_py_next_invoice_number(auth)
                    if next_num > auth.invoice_number_to:
                        raise UserError(
                            _(
                                "La faja de numeración está agotada "
                                "para el timbrado %(timbrado)s.",
                                timbrado=auth.name,
                            )
                        )
                    auth.check_number_available(next_num, exclude_move_id=move.id)
                    move.l10n_py_invoice_number = next_num
        return super()._post(soft=soft)

    def _l10n_py_find_authorization(self):
        """Timbrado para el documento cuando el usuario no eligió uno: el del
        diario si corresponde al tipo de documento; si no, uno vigente de la
        compañía para ese tipo y el mismo establecimiento y punto."""
        self.ensure_one()
        Auth = self.env["account.authorization"]
        doc_type = self.l10n_latam_document_type_id
        journal_auth = self.journal_id.l10n_py_authorization_id
        if journal_auth and (
            not journal_auth.l10n_latam_document_type_id
            or journal_auth.l10n_latam_document_type_id == doc_type
        ):
            return journal_auth
        if not doc_type:
            return Auth
        domain = [
            ("company_id", "=", self.company_id.id),
            ("l10n_latam_document_type_id", "=", doc_type.id),
        ]
        if journal_auth:
            domain += [
                ("establishment", "=", journal_auth.establishment),
                ("expedition_point", "=", journal_auth.expedition_point),
            ]
        candidates = Auth.search(domain).filtered(lambda a: a.state != "expired")
        # sin timbrado en el diario solo se elige si no hay ambigüedad
        return candidates[:1] if journal_auth or len(candidates) == 1 else Auth

    def _l10n_py_next_invoice_number(self, auth):
        """Siguiente número del timbrado.

        El ``UPDATE`` sin cambios sobre la fila del timbrado serializa a los
        emisores concurrentes: bajo REPEATABLE READ la segunda transacción
        recibe un error de serialización (que Odoo reintenta completo) en
        lugar de calcular el mismo ``MAX`` sobre su instantánea, como pasaba
        con ``SELECT ... FOR UPDATE``.
        """
        self.env["account.move"].flush_model(
            ["l10n_py_invoice_number", "l10n_py_authorization_id"]
        )
        self.env.cr.execute(
            "UPDATE account_authorization SET write_date = write_date WHERE id = %s",
            (auth.id,),
        )
        max_num = self._l10n_py_last_used_number(auth)
        return max(max_num + 1, auth.invoice_number_from or 1)

    @api.model
    def _l10n_py_last_used_number(self, auth):
        """Último número usado del timbrado (0 si no hay). Los módulos que
        numeran otros documentos con timbrado lo extienden."""
        self.env.cr.execute(
            """
            SELECT COALESCE(MAX(l10n_py_invoice_number), 0)
            FROM account_move
            WHERE l10n_py_authorization_id = %s
              AND l10n_py_invoice_number > 0
              AND move_type IN ('out_invoice', 'out_refund')
            """,
            (auth.id,),
        )
        return self.env.cr.fetchone()[0]

    # ============== COMPUTE METHODS ==============

    @api.depends(
        "l10n_py_authorization_id",
        "l10n_py_invoice_number",
    )
    def _compute_l10n_py_full_invoice_number(self):
        """Calcular número completo de factura (formato: 001-001-0000001)"""
        for move in self:
            if move.l10n_py_authorization_id and move.l10n_py_invoice_number:
                auth = move.l10n_py_authorization_id
                number_str = str(move.l10n_py_invoice_number).zfill(7)
                move.l10n_py_full_invoice_number = (
                    f"{auth.establishment}-{auth.expedition_point}-{number_str}"
                )
            else:
                move.l10n_py_full_invoice_number = False

    @api.depends("commercial_partner_id", "l10n_latam_document_type_id", "company_id")
    def _compute_l10n_py_timbrado_partner_id(self):
        """El timbrado es del proveedor, salvo en la autofactura, que la emite la
        propia compañía."""
        self_invoice = self.env.ref("l10n_py_account.dc_py_af", False)
        for move in self:
            if self_invoice and move.l10n_latam_document_type_id == self_invoice:
                partner = move.company_id.partner_id.commercial_partner_id
            else:
                partner = move.commercial_partner_id
            move.l10n_py_timbrado_partner_id = partner

    def _l10n_py_round(self, amount):
        """Único punto de redondeo de importes SIFEN: la precisión de la moneda
        del documento (guaraníes sin decimales; 2 decimales en el resto)."""
        self.ensure_one()
        currency = self.currency_id or self.company_id.currency_id
        return currency.round(amount) if currency else round(amount, 2)

    def _l10n_py_line_iva_params(self, line):
        """``(tasa, afectación, proporción)`` de una línea a partir de sus
        impuestos (ver ``account.tax._l10n_py_get_iva_params``)."""
        return line.tax_ids._l10n_py_get_iva_params()

    def _l10n_py_line_amounts(self, line):
        """Importes SIFEN de una línea (grupo E7/E8), sin redondear.

        SIFEN trabaja con precios **IVA incluido** (E721 dPUniProSer "incluidos
        impuestos"), sea cual sea la configuración del impuesto en Odoo. Todo
        se deriva de ``price_total`` (total de la línea con impuestos, neto de
        descuento), de modo que la aritmética del ítem cierra:
        ``(unit_price - unit_discount) * cantidad = total``.

        Devuelve dict con ``total`` (EA008 dTotOpeItem), ``unit_price`` (E721,
        con IVA y antes de descuento), ``unit_discount`` (EA002, por unidad),
        ``discount`` (descuento total de la línea), ``base`` (E735
        dBasGravIVA), ``iva`` (E736 dLiqIVAItem), ``exempt_base`` (E737
        dBasExe, solo distinto de cero en gravado parcial), ``rate``,
        ``affectation``, ``proportion``.

        Fórmulas del gravado parcial (Nota Técnica 13), con ``p`` proporción
        gravada y ``t`` tasa: base = 100·total·p / (10000 + t·p); exenta =
        100·total·(100 − p) / (10000 + t·p); IVA = base·t/100.
        """
        rate, affectation, proportion = self._l10n_py_line_iva_params(line)
        total = line.price_total
        qty = line.quantity
        disc = (line.discount or 0.0) / 100.0
        if qty and disc < 1.0:
            unit_price = total / (qty * (1.0 - disc))
        else:
            # 100 % de descuento o sin cantidad: el precio sale de los impuestos
            unit_price = line.tax_ids.compute_all(
                line.price_unit,
                currency=line.currency_id,
                quantity=1.0,
                product=line.product_id,
                partner=line.partner_id,
            )["total_included"]
        unit_price = round(unit_price, 8)
        unit_discount = round(unit_price * disc, 8)
        discount = unit_discount * qty
        if affectation == "1" and rate:
            base = total / (1 + rate / 100.0)
            iva = total - base
            exempt_base = 0.0
        elif affectation == "4" and rate:
            denominator = 10000.0 + rate * proportion
            base = 100.0 * total * proportion / denominator
            exempt_base = 100.0 * total * (100.0 - proportion) / denominator
            iva = base * rate / 100.0
        else:
            base = iva = exempt_base = 0.0
        return {
            "total": total,
            "unit_price": unit_price,
            "unit_discount": unit_discount,
            "discount": discount,
            "base": base,
            "iva": iva,
            "exempt_base": exempt_base,
            "rate": rate,
            "affectation": affectation,
            "proportion": proportion,
        }

    @api.depends(
        "invoice_line_ids.price_subtotal",
        "invoice_line_ids.price_total",
        "invoice_line_ids.discount",
        "invoice_line_ids.tax_ids",
        "invoice_line_ids.tax_ids.l10n_py_iva_affectation",
        "invoice_line_ids.tax_ids.l10n_py_iva_rate",
        "invoice_line_ids.tax_ids.l10n_py_taxable_proportion",
        "currency_id",
    )
    def _compute_l10n_py_iva(self):
        """Desglose de IVA según SIFEN (grupo F) a partir de la afectación de
        cada impuesto, nunca del porcentaje del importe calculado.

        Los totales son la suma de los importes **ya redondeados** de cada
        ítem, que es lo que SIFEN recalcula a partir del XML. En el gravado
        parcial la parte gravada (base + IVA) va al subtotal de su tasa y la
        parte exenta al subtotal exento, de modo que F008 = suma de EA008.
        """
        for move in self:
            subtotal_10 = iva_10 = base_10 = 0.0
            subtotal_5 = iva_5 = base_5 = 0.0
            exempt = exonerated = discount = 0.0
            r = move._l10n_py_round

            for line in move.invoice_line_ids.filtered(
                lambda line: line.display_type == "product"
            ):
                amounts = move._l10n_py_line_amounts(line)
                total = r(amounts["total"])
                exempt_part = r(amounts["exempt_base"])
                discount += amounts["discount"]
                if amounts["affectation"] in ("1", "4") and amounts["rate"] == 10:
                    subtotal_10 += total - exempt_part  # F005
                    iva_10 += r(amounts["iva"])  # F016
                    base_10 += r(amounts["base"])  # F019
                    exempt += exempt_part
                elif amounts["affectation"] in ("1", "4") and amounts["rate"] == 5:
                    subtotal_5 += total - exempt_part  # F004
                    iva_5 += r(amounts["iva"])  # F015
                    base_5 += r(amounts["base"])  # F018
                    exempt += exempt_part
                elif amounts["affectation"] == "2":
                    exonerated += total  # F003
                else:
                    exempt += total  # F002

            move.l10n_py_amount_subtotal_10 = r(subtotal_10)
            move.l10n_py_amount_iva_10 = r(iva_10)
            move.l10n_py_base_10 = r(base_10)
            move.l10n_py_amount_subtotal_5 = r(subtotal_5)
            move.l10n_py_amount_iva_5 = r(iva_5)
            move.l10n_py_base_5 = r(base_5)
            move.l10n_py_amount_exempt = r(exempt)
            move.l10n_py_amount_exonerated = r(exonerated)
            move.l10n_py_amount_discount = r(discount)
            move.l10n_py_amount_iva_total = r(iva_10 + iva_5)  # F014
            move.l10n_py_base_total = r(base_10 + base_5)  # F020
            total_operation = r(exempt + exonerated + subtotal_5 + subtotal_10)  # F008
            move.l10n_py_total_operation = total_operation
            # dRedon: diferencia entre el total a pagar de Odoo y el total de
            # operación SIFEN (0 en guaraníes, donde todo es entero).
            move.l10n_py_amount_rounding = r(
                (move.amount_total or 0.0) - total_operation
            )

    def _compute_l10n_py_pyg_currency_id(self):
        self.l10n_py_pyg_currency_id = self.env.ref("base.PYG")

    def _l10n_py_get_exchange_rate(self):
        """Guaraníes por unidad de la moneda del documento.

        El tipo de cambio cargado a mano manda; si está vacío se usa la
        cotización de Odoo. Devuelve 0 si no hay ninguna (o si el documento ya
        está en guaraníes), para no informar un cambio inventado.
        """
        self.ensure_one()
        currency = self.currency_id
        if not currency or currency.name == "PYG":
            return 0.0
        if self.l10n_py_exchange_rate > 0:
            return self.l10n_py_exchange_rate
        company_currency = self.company_id.currency_id
        if company_currency.name == "PYG" and self.invoice_currency_rate:
            rate = 1 / self.invoice_currency_rate
        else:
            rate = currency._get_conversion_rate(
                currency,
                self.env.ref("base.PYG"),
                self.company_id,
                self.invoice_date or fields.Date.context_today(self),
            )
        # Odoo devuelve 1 cuando la moneda no tiene cotización cargada
        return 0.0 if rate == 1.0 else round(rate, 4)

    @api.depends(
        "amount_total",
        "l10n_py_exchange_rate",
        "currency_id",
        "invoice_currency_rate",
        "invoice_date",
    )
    def _compute_l10n_py_total_pyg(self):
        """Total en guaraníes (F023): el total del documento si ya está en
        guaraníes, o convertido con el tipo de cambio si es moneda extranjera."""
        for move in self:
            if move.currency_id.name == "PYG":
                move.l10n_py_amount_total_pyg = move.amount_total
            else:
                move.l10n_py_amount_total_pyg = float_round(
                    move.amount_total * move._l10n_py_get_exchange_rate(),
                    precision_digits=0,
                )

    @api.depends("amount_total", "currency_id")
    def _compute_l10n_py_amount_total_words(self):
        """Convertir total a letras en español"""
        # Mapa de nombres en español para monedas comunes en Paraguay
        _CURRENCY_NAMES_ES = {
            "PYG": "guaraníes",
            "USD": "dólares americanos",
            "BRL": "reales",
            "EUR": "euros",
            "ARS": "pesos argentinos",
        }
        for move in self:
            if move.amount_total:
                currency_code = move.currency_id.name or ""
                currency_name = _CURRENCY_NAMES_ES.get(
                    currency_code,
                    move.currency_id.currency_unit_label or "guaraníes",
                )
                decimals = move.currency_id.decimal_places
                units, cents = divmod(
                    round(move.amount_total * 10**decimals), 10**decimals
                )
                amount_words = num2words(units, lang="es")
                if cents:
                    amount_words += f" con {cents:0{decimals}d}/{10**decimals}"
                move.l10n_py_amount_total_words = (
                    f"{amount_words} {currency_name}".capitalize()
                )
            else:
                move.l10n_py_amount_total_words = False

    # ============== CONSTRAINT METHODS ==============

    @api.constrains("l10n_py_authorization_id", "l10n_py_invoice_number")
    def _check_authorization_number(self):
        """Validar que el número de factura esté dentro del rango autorizado"""
        for move in self:
            if move.l10n_py_authorization_id and move.l10n_py_invoice_number:
                move.l10n_py_authorization_id.check_number_available(
                    move.l10n_py_invoice_number,
                    exclude_move_id=move.id,
                )

    @api.constrains("l10n_py_authorization_id")
    def _check_authorization_validity(self):
        """Validar que el timbrado esté vigente"""
        for move in self:
            if move.l10n_py_authorization_id:
                move.l10n_py_authorization_id.check_validity()

    @api.constrains(
        "l10n_py_supplier_timbrado_id",
        "invoice_date",
        "partner_id",
        "l10n_latam_document_type_id",
    )
    def _check_l10n_py_supplier_timbrado(self):
        """El timbrado debe ser del proveedor y estar vigente en la fecha de
        emisión del comprobante, no en la de carga: una factura emitida en
        término se puede registrar después."""
        for move in self:
            timbrado = move.l10n_py_supplier_timbrado_id
            if (
                not timbrado
                or move.state == "cancel"
                or not move.is_purchase_document(include_receipts=True)
            ):
                continue
            owner = move.l10n_py_timbrado_partner_id
            if owner and timbrado.partner_id.commercial_partner_id != owner:
                raise ValidationError(
                    self.env._(
                        "El timbrado %(timbrado)s es de %(owner)s, no de %(partner)s.",
                        timbrado=timbrado.name,
                        owner=timbrado.partner_id.display_name,
                        partner=owner.display_name,
                    )
                )
            date = move.invoice_date
            if not date:
                continue
            if timbrado.date_to and date > timbrado.date_to:
                raise ValidationError(
                    self.env._(
                        "El timbrado %(timbrado)s de %(partner)s venció el "
                        "%(date_to)s y la factura tiene fecha %(date)s.",
                        timbrado=timbrado.name,
                        partner=timbrado.partner_id.display_name,
                        date_to=format_date(self.env, timbrado.date_to),
                        date=format_date(self.env, date),
                    )
                )
            if timbrado.date_from and date < timbrado.date_from:
                raise ValidationError(
                    self.env._(
                        "El timbrado %(timbrado)s de %(partner)s rige desde el "
                        "%(date_from)s y la factura tiene fecha %(date)s.",
                        timbrado=timbrado.name,
                        partner=timbrado.partner_id.display_name,
                        date_from=format_date(self.env, timbrado.date_from),
                        date=format_date(self.env, date),
                    )
                )

    # ============== ONCHANGE METHODS ==============

    @api.onchange("l10n_py_authorization_id")
    def _onchange_authorization_id(self):
        """Limpiar número al cambiar timbrado — se asigna en action_post"""
        if self.l10n_py_authorization_id:
            self.l10n_py_invoice_number = 0

    @api.onchange("partner_id", "l10n_latam_document_type_id")
    def _onchange_l10n_py_timbrado_partner(self):
        """Quitar el timbrado si al cambiar el proveedor deja de corresponder"""
        timbrado = self.l10n_py_supplier_timbrado_id
        if (
            timbrado
            and timbrado.partner_id.commercial_partner_id
            != self.l10n_py_timbrado_partner_id._origin
        ):
            self.l10n_py_supplier_timbrado_id = False
