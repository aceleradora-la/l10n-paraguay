# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import logging
import re
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from odoo.addons.l10n_py_edi_base.services.qr_generator import QRGenerator

_logger = logging.getLogger(__name__)

APPROVED = ("accepted", "accepted_obs")
MAX_ITEM_INFO = 500
MAX_SERIAL = 10
MAX_LOT = 80


class Remission(models.Model):
    """Nota de remisión electrónica (tipo 7 de SIFEN).

    Con un conector que firma localmente, el documento se firma al emitir y se
    guarda antes de transmitir: el KuDE puede salir con la mercadería aunque
    SIFEN no responda, y siempre se reenvía ese mismo XML.
    """

    _inherit = "l10n_py.remission"

    l10n_py_edi_status = fields.Selection(
        [
            ("to_send", "Pendiente de envío"),
            ("sent", "Enviada"),
            ("processing", "En proceso"),
            ("accepted", "Aprobada"),
            ("accepted_obs", "Aprobada con observaciones"),
            ("rejected", "Rechazada"),
            ("error", "Error de envío"),
            ("to_cancel", "Cancelación en proceso"),
            ("cancelled", "Cancelada"),
        ],
        string="Estado SIFEN",
        readonly=True,
        copy=False,
        index=True,
        tracking=True,
    )
    l10n_py_cdc = fields.Char(string="CDC", readonly=True, copy=False)
    l10n_py_security_code = fields.Char(readonly=True, copy=False)
    l10n_py_edi_signed = fields.Boolean(
        readonly=True, copy=False, help="Firmada en Odoo: se reenvía el mismo XML."
    )
    l10n_py_edi_xml = fields.Binary(string="XML firmado", readonly=True, copy=False)
    l10n_py_edi_xml_filename = fields.Char(compute="_compute_l10n_py_edi_xml_filename")
    l10n_py_qr_string = fields.Char(readonly=True, copy=False)
    l10n_py_edi_batch_id = fields.Char(string="Lote", readonly=True, copy=False)
    l10n_py_edi_protocol = fields.Char(string="Protocolo", readonly=True, copy=False)
    l10n_py_edi_approval_date = fields.Datetime(
        string="Fecha de aprobación", readonly=True, copy=False
    )
    l10n_py_edi_message = fields.Text(
        string="Respuesta de SIFEN", readonly=True, copy=False
    )
    l10n_py_edi_retryable = fields.Boolean(readonly=True, copy=False)
    l10n_py_edi_deadline = fields.Datetime(
        string="Plazo de transmisión",
        compute="_compute_l10n_py_edi_deadline",
        store=True,
    )
    l10n_py_edi_event_ids = fields.One2many("l10n_py.edi.event", "remission_id")

    @api.depends("l10n_py_cdc")
    def _compute_l10n_py_edi_xml_filename(self):
        for remission in self:
            remission.l10n_py_edi_xml_filename = f"{remission.l10n_py_cdc or 'NR'}.xml"

    @api.depends("issue_date", "mode")
    def _compute_l10n_py_edi_deadline(self):
        hours = int(
            self.env["account.move"]
            .sudo()
            ._l10n_py_get_param("l10n_py.transmission_hours", 72)
        )
        for remission in self:
            remission.l10n_py_edi_deadline = (
                remission.issue_date + timedelta(hours=hours)
                if remission.mode == "electronic" and remission.issue_date
                else False
            )

    # ------------------------------------------------------------------
    # Validaciones
    # ------------------------------------------------------------------

    def _edi_get_connector(self):
        """Conector de la empresa (vacío si no hay). El depósito no tiene
        acceso a sus credenciales: se usa con sudo."""
        self.ensure_one()
        return (
            self.env["l10n_py.edi.connector"]
            .sudo()
            .search([("company_id", "=", self.company_id.id)], limit=1)
        )

    def _get_issue_errors(self):
        errors = super()._get_issue_errors()
        if self.mode == "electronic":
            errors += self._get_edi_errors()
        return errors

    def _edi_location_errors(self, partner, label):
        errors = []
        if partner.country_id and partner.country_id.code != "PY":
            return [self.env._("%s: SIFEN solo admite direcciones de Paraguay.", label)]
        if partner.city and not partner.city_id:
            errors.append(self.env._("%s: elija la ciudad del catálogo.", label))
        elif partner.city_id and not partner.city_id.l10n_py_code:
            errors.append(
                self.env._(
                    "%s: la ciudad no tiene código SET, cárguelo en la ciudad.", label
                )
            )
        if partner.state_id and not partner.state_id.l10n_py_code:
            errors.append(self.env._("%s: el departamento no tiene código SET.", label))
        return errors

    def _edi_person_errors(self, partner, label):
        """Contribuyente con RUC, o no contribuyente con documento."""
        if partner.l10n_py_taxpayer_type == "2":
            if (
                partner.l10n_py_doc_type in (False, "5")
                or not partner.l10n_py_doc_number
            ):
                return [self.env._("%s: complete tipo y número de documento.", label)]
        elif not partner.l10n_py_ruc:
            return [
                self.env._(
                    "%s: cargue el RUC, o márquelo como no contribuyente con su "
                    "documento de identidad.",
                    label,
                )
            ]
        return []

    def _get_edi_errors(self):
        """Lo que SIFEN pide además de la RG 41/2014."""
        self.ensure_one()
        errors = []
        company = self.company_id
        company_partner = company.partner_id
        if not self._edi_get_connector():
            errors.append(
                self.env._("Configure el conector de facturación electrónica.")
            )
        if not company.sudo().l10n_py_ruc:
            errors.append(self.env._("La empresa no tiene RUC."))
        if not company_partner.city_id.l10n_py_code:
            errors.append(self.env._("La ciudad de la empresa no tiene código SET."))
        if self.partner_id != company_partner:
            errors += self._edi_person_errors(
                self.partner_id, self.env._("Destinatario")
            )
        if len(self.partner_id.name or "") < 4:
            errors.append(
                self.env._("El nombre del destinatario lleva al menos 4 letras.")
            )
        if self.motive == "7" and self.partner_id != company_partner:
            if self.partner_id.l10n_py_ruc != company.sudo().l10n_py_ruc:
                errors.append(
                    self.env._(
                        "Entre locales, el destinatario debe ser la propia empresa."
                    )
                )
        errors += self._edi_location_errors(
            self.departure_partner_id, self.env._("Punto de partida")
        )
        errors += self._edi_location_errors(
            self.delivery_partner_id, self.env._("Punto de llegada")
        )
        return errors + self._edi_transport_errors() + self._edi_invoice_errors()

    def _edi_transport_errors(self):
        errors = []
        carrier = self._get_carrier()
        if self.transport_type == "2" and carrier:
            errors += self._edi_person_errors(carrier, self.env._("Transportista"))
        for partner, label in (
            (carrier, self.env._("transportista")),
            (self.driver_id, self.env._("chofer")),
        ):
            if partner and not 4 <= len(partner.name or "") <= 60:
                errors.append(
                    self.env._(
                        "El nombre del %s debe tener entre 4 y 60 letras.", label
                    )
                )
        if len(self._format_address(carrier)) > 150:
            errors.append(
                self.env._("La dirección del transportista supera las 150 letras.")
            )
        driver_number = self._edi_document_number(self.driver_id)
        if self.driver_id and not re.fullmatch(r"[0-9A-Za-z-]{1,20}", driver_number):
            errors.append(self.env._("El documento del chofer no es válido."))
        if self.motive == "5" and len(self.import_clearance_number or "") != 16:
            errors.append(
                self.env._("El despacho de importación debe tener 16 caracteres.")
            )
        if self.transport_mode == "3" and len(self.flight_number or "") != 6:
            errors.append(self.env._("Indique el número de vuelo (6 caracteres)."))
        return errors

    def _edi_invoice_errors(self):
        errors = []
        if self.motive == "1" and not self._edi_associated_invoices():
            today = self._today()
            estimated = self.estimated_invoice_date
            if not estimated:
                errors.append(
                    self.env._(
                        "La factura no está aprobada por SIFEN: envíela antes o "
                        "indique la fecha estimada de facturación."
                    )
                )
            elif (estimated.year, estimated.month) > (today.year, today.month):
                errors.append(
                    self.env._(
                        "La fecha estimada de facturación no puede pasar de este mes."
                    )
                )
        return errors

    # ------------------------------------------------------------------
    # Datos del documento
    # ------------------------------------------------------------------

    @api.model
    def _edi_document_number(self, partner):
        number = partner.l10n_py_doc_number or partner.l10n_py_ruc or partner.vat or ""
        return re.sub(r"[.\s]", "", number)

    def _edi_associated_invoices(self):
        """Facturas que SIFEN admite como documento asociado: las electrónicas
        aprobadas y las impresas."""
        return self.sudo().invoice_ids.filtered(
            lambda move: move.l10n_py_edi_status in APPROVED
            or self._edi_is_printed_invoice(move)
        )

    @api.model
    def _edi_is_printed_invoice(self, move):
        auth = move.l10n_py_authorization_id
        # El medio del timbrado lo agrega l10n_py_vat_book
        return (
            "l10n_py_document_medium" in auth._fields
            and auth.l10n_py_document_medium == "printed"
        )

    def _prepare_edi_associated_documents(self):
        documents = []
        for move in self._edi_associated_invoices():
            if move.l10n_py_edi_status in APPROVED:
                documents.append({"tipoAsociacion": 1, "cdc": move.l10n_py_cdc})
                continue
            auth = move.l10n_py_authorization_id
            documents.append(
                {
                    "tipoAsociacion": 2,
                    "timbrado": auth.name,
                    "establecimiento": auth.establishment,
                    "punto": auth.expedition_point,
                    "numero": move.l10n_py_invoice_number,
                    "tipoDocumentoImpreso": 1,
                    "fecha": fields.Date.to_string(move.invoice_date),
                }
            )
        return documents

    def _prepare_edi_customer(self):
        company = self.company_id
        data = self.env["account.move"]._prepare_customer_data(self.partner_id)
        if self.partner_id == company.partner_id or self.motive == "7":
            data.update(
                {
                    "naturalezaReceptor": "1",
                    "tipoOperacion": "1",
                    "contribuyente": True,
                    "ruc": company.l10n_py_ruc,
                    "dvReceptor": company.l10n_py_dv,
                    "tipoContribuyente": (
                        "2" if company.partner_id.is_company else "1"
                    ),
                }
            )
            data.pop("documentoTipo", None)
            data.pop("documentoNumero", None)
        return data

    def _prepare_edi_location(self, partner):
        return {
            "direccion": " ".join(
                part for part in (partner.street, partner.street2) if part
            )[:255],
            "numeroCasa": getattr(partner, "street_number", False) or 0,
            "departamento": partner.state_id.l10n_py_code,
            "ciudad": partner.city_id.l10n_py_code,
            "ciudadDescripcion": (
                partner.city_id.l10n_py_set_name or partner.city_id.name
            ),
        }

    def _prepare_edi_carrier(self):
        carrier = self._get_carrier()
        company = self.company_id
        own = carrier == company.partner_id
        taxpayer = own or carrier.l10n_py_taxpayer_type != "2"
        driver = self.driver_id
        data = {
            "naturaleza": "1" if taxpayer else "2",
            "nombre": carrier.name,
            "direccion": self._format_address(carrier),
            "choferDocumento": self._edi_document_number(driver),
            "choferNombre": driver.name,
            "choferDireccion": self._format_address(driver)[:255],
        }
        if taxpayer:
            data["ruc"] = company.l10n_py_ruc if own else carrier.l10n_py_ruc
            data["dv"] = company.l10n_py_dv if own else carrier.l10n_py_ruc_dv
        else:
            data["documentoTipo"] = int(carrier.l10n_py_doc_type)
            data["documentoNumero"] = carrier.l10n_py_doc_number
        return data

    def _prepare_edi_transport(self):
        data = {
            "modalidad": int(self.transport_mode),
            "tipo": int(self.transport_type),
            "responsableFlete": int(self.freight_payer),
            "fechaInicio": fields.Date.to_string(self.date_start),
            "fechaFin": fields.Date.to_string(self.date_end),
            "salida": self._prepare_edi_location(self.departure_partner_id),
            "entregas": [self._prepare_edi_location(self.delivery_partner_id)],
            "vehiculos": [
                {
                    "tipo": vehicle.vehicle_type,
                    "marca": vehicle.brand,
                    "tipoIdentificacion": int(vehicle.identification_type),
                    "numero": vehicle.number,
                    "datosAdicionales": vehicle.additional_data or "",
                    "numeroVuelo": (
                        self.flight_number if self.transport_mode == "3" else ""
                    ),
                }
                for vehicle in self.vehicle_ids
            ],
            "transportista": self._prepare_edi_carrier(),
        }
        if self.import_clearance_number and self.motive == "5":
            data["numeroDespachoImportacion"] = self.import_clearance_number
        country = self.partner_id.country_id
        if self.motive == "3" and country and country.code != "PY":
            data["paisDestino"] = self.env["account.move"]._get_country_alpha3(country)
            data["paisDestinoDescripcion"] = country.name[:50]
        return data

    def _edi_split_lots(self, item):
        """``[(cantidad, lotes)]``: un ítem admite 500 caracteres de
        información, así que las listas largas se reparten en varios ítems."""
        lots = item["lots"]
        total = sum(lot["quantity"] for lot in lots)
        quantity = item["base_quantity"]
        if not lots or abs(total - quantity) > 1e-6:
            return [(quantity, lots)]
        chunks = [[]]
        for lot in lots:
            if len(self._edi_lots_text(item, chunks[-1] + [lot])) > MAX_ITEM_INFO:
                chunks.append([])
            chunks[-1].append(lot)
        return [(sum(lot["quantity"] for lot in chunk), chunk) for chunk in chunks]

    def _edi_lots_text(self, item, lots):
        if not lots:
            return ""
        return self._format_lots(dict(item, lots=lots), width=10**6)[0]

    def _prepare_edi_items(self):
        items = []
        for item in self._get_goods():
            product = self.env["product.product"].browse(item["product_id"])
            for quantity, lots in self._edi_split_lots(item):
                data = {
                    "codigo": (item["code"] or f"PROD-{product.id}")[:50],
                    "descripcion": item["name"][:2000],
                    "ncm": product.l10n_py_ncm_code or "",
                    "unidadMedida": product.l10n_py_unit_code or 77,
                    "cantidad": quantity,
                    "informacionAdicional": self._edi_lots_text(item, lots)[
                        :MAX_ITEM_INFO
                    ],
                }
                if len(lots) == 1:
                    name = lots[0]["name"]
                    if item["tracking"] == "serial" and len(name) <= MAX_SERIAL:
                        data["rastreo"] = {"serie": name}
                    elif item["tracking"] == "lot" and len(name) <= MAX_LOT:
                        data["rastreo"] = {"lote": name}
                items.append(data)
        return items

    def _prepare_edi_data(self):
        """Documento en el formato común a todos los conectores."""
        self.ensure_one()
        auth = self.authorization_id
        issue_date = self.issue_date - timedelta(hours=3)
        motive = int(self.motive)
        data = {
            "tipoDocumento": 7,
            "establecimiento": auth.establishment,
            "punto": auth.expedition_point,
            "numero": f"{self.number_first:07d}",
            "timbrado": auth.name,
            "timbradoFechaInicio": fields.Date.to_string(auth.date_from),
            "timbradoFechaFin": fields.Date.to_string(auth.date_to),
            "descripcion": self.name,
            "observacion": self.note or "",
            "fecha": issue_date.strftime("%Y-%m-%dT%H:%M:%S"),
            "tipoEmision": 1,
            "moneda": "PYG",
            "receiptId": f"NR-{self.company_id.id}-{self.id}",
            "codigoSeguridadAleatorio": self.l10n_py_security_code,
            "informacionFiscal": ". ".join(self._get_cargo_legends()),
            "informacionEmisor": " ".join((self.note or "").split())[:3000],
            "cliente": self._prepare_edi_customer(),
            "items": self._prepare_edi_items(),
            "remision": {
                "motivo": motive,
                "motivoDescripcion": (
                    self.motive_description if self.motive == "99" else ""
                ),
                "responsable": int(self.responsible),
                "kilometros": self.kilometers,
            },
            "transporte": self._prepare_edi_transport(),
        }
        if self.freight_amount and self.transport_type == "2":
            data["remision"]["costoFlete"] = self.freight_amount
        documents = self._prepare_edi_associated_documents()
        if documents:
            data["documentosAsociados"] = documents
        elif self.estimated_invoice_date and self.motive == "1":
            data["remision"]["fechaEstimada"] = fields.Date.to_string(
                self.estimated_invoice_date
            )
        return data

    # ------------------------------------------------------------------
    # Emisión y envío
    # ------------------------------------------------------------------

    def _assign_number(self):
        if self.mode == "electronic" and self.number_first:
            # Rechazada y corregida: el número no llegó a usarse en SIFEN
            self.authorization_id.sudo().check_validity()
            return None
        return super()._assign_number()

    def _after_issue(self):
        if self.mode != "electronic":
            return super()._after_issue()
        remission = self.sudo()
        remission.write(
            {
                "l10n_py_security_code": self.l10n_py_security_code
                or self.env["account.move"]._generate_security_code(),
                "l10n_py_edi_status": "to_send",
                "l10n_py_edi_message": False,
            }
        )
        connector = self._edi_get_connector()
        if connector.supports("deferred"):
            document = connector.sign_document(remission._prepare_edi_data())
            remission.write(
                {
                    "l10n_py_edi_signed": True,
                    **self._edi_document_vals(document),
                }
            )
        # El número y el documento firmado quedan guardados pase lo que pase
        # con el envío
        self.env["account.move"]._l10n_py_commit_if_possible()
        self._edi_send()
        if self._edi_can_print():
            return self.action_print()
        return False

    @api.model
    def _edi_document_vals(self, document):
        """CDC, QR y XML que haya devuelto el conector."""
        vals = {}
        if document.get("cdc"):
            vals["l10n_py_cdc"] = document["cdc"]
        if document.get("qr"):
            vals["l10n_py_qr_string"] = document["qr"]
        if document.get("xml"):
            xml = document["xml"]
            xml = xml.encode() if isinstance(xml, str) else xml
            vals["l10n_py_edi_xml"] = base64.b64encode(xml)
        return vals

    def _edi_payload(self):
        if self.l10n_py_edi_signed:
            xml = base64.b64decode(self.l10n_py_edi_xml).decode()
            return {"tipoDocumento": 7, "xmlFirmado": xml}
        return self._prepare_edi_data()

    def _edi_send(self):
        """Transmite el documento. Un error de red no revierte la emisión."""
        self.ensure_one()
        remission = self.sudo()
        if remission.state != "issued" or remission.l10n_py_edi_status not in (
            "to_send",
            "error",
        ):
            return
        Move = self.env["account.move"].sudo()
        connector = self._edi_get_connector()
        if not connector:
            raise UserError(
                self.env._("Configure el conector de facturación electrónica.")
            )
        payload = remission._edi_payload()
        remission.write({"l10n_py_edi_status": "sent", "l10n_py_edi_batch_id": False})
        # Un envío interrumpido queda "enviada" y se resuelve consultando
        Move._l10n_py_commit_if_possible()
        raw = Move._l10n_py_call_connector(
            connector, lambda: [connector.send_document(payload)], 1
        )[0]
        result = Move._l10n_py_normalize_result(raw)
        if result.get("uncertain") and result["status"] == "error":
            if remission.l10n_py_cdc:
                # Pudo haber llegado: se consulta por CDC antes de reenviar
                result = dict(result, status="processing")
        remission._edi_apply_result(result)
        Move._l10n_py_commit_if_possible()

    def _edi_apply_result(self, result):
        self.ensure_one()
        status = result["status"]
        documents = result["result"].get("deList") or []
        document = documents[0] if documents else {}
        errors = self.env["account.move"]._l10n_py_format_errors(result.get("errors"))
        vals = {
            "l10n_py_edi_status": status,
            "l10n_py_edi_message": errors
            or document.get("message")
            or result.get("error")
            or False,
            "l10n_py_edi_retryable": bool(result.get("retryable")),
        }
        if result["result"].get("loteId"):
            vals["l10n_py_edi_batch_id"] = result["result"]["loteId"]
        if status == "rejected":
            # Hay que corregir y volver a firmar
            vals["l10n_py_edi_signed"] = False
        else:
            vals.update(self._edi_document_vals(document))
        if status in APPROVED:
            vals["l10n_py_edi_protocol"] = document.get("protocol") or False
            vals["l10n_py_edi_approval_date"] = (
                self.env["account.move"]._l10n_py_parse_datetime(
                    document.get("approval_date")
                )
                or fields.Datetime.now()
            )
        self.write(vals)
        if status == "rejected":
            self.message_post(body=self.env._("Rechazada por SIFEN: %s", errors or "-"))

    def action_edi_send(self):
        self.ensure_one()
        self._edi_send()

    def action_edi_correct(self):
        """Rechazada: vuelve a borrador con su número para corregirla."""
        self.ensure_one()
        if self.state != "issued" or self.l10n_py_edi_status != "rejected":
            raise UserError(
                self.env._("Solo se corrigen notas de remisión rechazadas.")
            )
        self.sudo().write({"state": "draft", "goods": False})

    def action_edi_check_status(self):
        for remission in self.sudo().filtered(
            lambda rem: rem.l10n_py_edi_status in ("sent", "processing", "to_cancel")
        ):
            remission._edi_check_status()

    def _edi_check_status(self):
        self.ensure_one()
        cancelling = self.l10n_py_edi_status == "to_cancel"
        refs = [self.l10n_py_cdc]
        if not cancelling:
            refs.insert(0, self.l10n_py_edi_batch_id)
        result = None
        for ref in filter(None, refs):
            result = self._edi_query_status(ref)
            if result is None or not result.get("not_found"):
                break
        if result is None:
            return
        documents = result["result"].get("deList") or []
        if documents and documents[0].get("cancelled"):
            self._edi_apply_cancel_state("accepted")
        elif cancelling:
            deadline = self._edi_cancel_deadline() + timedelta(hours=24)
            if result["status"] in APPROVED and fields.Datetime.now() > deadline:
                self._edi_apply_cancel_state("rejected")
        elif result.get("not_found"):
            # SIFEN nunca la recibió: queda para reenviar
            self._edi_apply_result(dict(result, status="error", retryable=True))
        elif result["status"] != "error" and (
            result["status"] != "processing" or documents
        ):
            self._edi_apply_result(result)

    def _edi_query_status(self, ref):
        """Resultado de la consulta para este documento, o ``None``."""
        Move = self.env["account.move"]
        try:
            raw = self._edi_get_connector().check_status(ref)
        except Exception as error:  # noqa: BLE001 - se vuelve a consultar
            _logger.warning(
                "Error consultando la nota de remisión %s: %s", self.name, error
            )
            return None
        result = Move._l10n_py_normalize_result(raw)
        documents = result["result"].get("deList") or []
        if len(documents) > 1:
            documents = [
                document
                for document in documents
                if document.get("cdc") == self.l10n_py_cdc
            ]
            if not documents:
                return None
            result = dict(
                result,
                status=documents[0].get("status") or result["status"],
                result=dict(result["result"], deList=documents),
            )
        return result

    @api.model
    def _cron_edi(self, limit=50):
        """Reenvía las pendientes y consulta las que esperan respuesta."""
        Move = self.env["account.move"]
        pending = self.search(
            [
                ("mode", "=", "electronic"),
                ("state", "=", "issued"),
                "|",
                ("l10n_py_edi_status", "=", "to_send"),
                "&",
                ("l10n_py_edi_status", "=", "error"),
                ("l10n_py_edi_retryable", "=", True),
            ],
            order="l10n_py_edi_deadline",
            limit=limit,
        )
        waiting = self.search(
            [("l10n_py_edi_status", "in", ("sent", "processing", "to_cancel"))],
            order="l10n_py_edi_deadline",
            limit=limit,
        )
        for remission in pending:
            try:
                remission._edi_send()
            except Exception:
                _logger.exception("Error enviando la remisión %s", remission.name)
        for remission in waiting:
            try:
                with self.env.cr.savepoint():
                    remission._edi_check_status()
            except Exception:
                _logger.exception("Error consultando la remisión %s", remission.name)
            Move._l10n_py_commit_if_possible()

    # ------------------------------------------------------------------
    # Cancelación
    # ------------------------------------------------------------------

    def _edi_cancel_deadline(self):
        hours = self.env["account.move"].CANCEL_LIMIT_HOURS["7"]
        return self.l10n_py_edi_approval_date + timedelta(hours=hours)

    def _edi_check_cancel_allowed(self):
        self.ensure_one()
        if self.l10n_py_edi_status not in APPROVED:
            raise UserError(
                self.env._(
                    "SIFEN solo cancela notas de remisión aprobadas: envíela antes."
                )
            )
        deadline = self._edi_cancel_deadline()
        if fields.Datetime.now() > deadline:
            raise UserError(
                self.env._(
                    "El plazo para cancelar venció el %s (168 horas desde la "
                    "aprobación).",
                    (deadline - timedelta(hours=3)).strftime("%d/%m/%Y %H:%M"),
                )
            )

    def _cancel(self, reason):
        if self.mode != "electronic" or self.l10n_py_edi_status == "rejected":
            # Rechazada: SIFEN no la tiene, alcanza con inutilizar el número
            return super()._cancel(reason)
        self._edi_check_cancel_allowed()
        self.sudo().cancel_reason = reason
        event = (
            self.env["l10n_py.edi.event"]
            .sudo()
            .create(
                {
                    "remission_id": self.id,
                    "company_id": self.company_id.id,
                    "cdc": self.l10n_py_cdc,
                    "event_type": "cancel",
                    "reason": reason,
                }
            )
        )
        event.action_send()
        if event.state in ("rejected", "error"):
            raise UserError(
                self.env._(
                    "SIFEN no aceptó la cancelación:\n%s",
                    event.errors or event.response_message,
                )
            )
        return None

    def _edi_apply_cancel_state(self, state):
        """Aplica el resultado del evento de cancelación."""
        self.ensure_one()
        if state != "sent":
            self.l10n_py_edi_event_ids.filtered(
                lambda event: event.event_type == "cancel" and event.state == "sent"
            ).state = state
        if state == "accepted":
            self.write({"state": "cancelled", "l10n_py_edi_status": "cancelled"})
            self.message_post(
                body=self.env._("Cancelada en SIFEN: %s", self.cancel_reason or "-")
            )
        elif state == "sent":
            self.l10n_py_edi_status = "to_cancel"
        elif self.l10n_py_edi_status == "to_cancel":
            self.write(
                {
                    "l10n_py_edi_status": "accepted",
                    "l10n_py_edi_message": self.env._(
                        "SIFEN no confirmó la cancelación: sigue aprobada."
                    ),
                    "cancel_reason": False,
                }
            )

    # ------------------------------------------------------------------
    # KuDE y correo
    # ------------------------------------------------------------------

    def _edi_can_print(self):
        """El KuDE necesita CDC y QR, y no vale si SIFEN rechazó el documento."""
        self.ensure_one()
        return bool(
            self.l10n_py_cdc
            and self.l10n_py_qr_string
            and self.l10n_py_edi_status != "rejected"
        )

    def action_print(self):
        self.ensure_one()
        if self.mode == "electronic" and not self._edi_can_print():
            raise UserError(
                self.env._(
                    "El KuDE se imprime con el documento firmado y no rechazado."
                )
            )
        return super().action_print()

    def _get_report(self):
        if self.mode == "electronic":
            return self.env.ref("l10n_py_stock_edi.action_report_remission_kude")
        return super()._get_report()

    def _get_qr_image(self):
        self.ensure_one()
        return QRGenerator.generate_image(self.l10n_py_qr_string)

    def _get_associated_cdcs(self):
        return [
            move.l10n_py_cdc
            for move in self._edi_associated_invoices()
            if move.l10n_py_edi_status in APPROVED
        ]

    def _get_cdc_groups(self):
        """CDC en grupos de cuatro, como lo pide el Manual Técnico."""
        cdc = self.l10n_py_cdc or ""
        return " ".join(cdc[i : i + 4] for i in range(0, len(cdc), 4))

    def action_edi_send_mail(self):
        """Correo al destinatario con el KuDE y el XML."""
        self.ensure_one()
        if self.l10n_py_edi_status not in APPROVED:
            raise UserError(
                self.env._("Envíe por correo una nota de remisión aprobada.")
            )
        report = self._get_report()
        pdf = report.sudo()._render_qweb_pdf(report.report_name, self.ids)[0]
        attachments = self.env["ir.attachment"].create(
            [
                {
                    "name": f"KuDE_{self.l10n_py_cdc}.pdf",
                    "raw": pdf,
                    "mimetype": "application/pdf",
                    "res_model": self._name,
                    "res_id": self.id,
                },
                {
                    "name": self.l10n_py_edi_xml_filename,
                    "datas": self.l10n_py_edi_xml,
                    "mimetype": "application/xml",
                    "res_model": self._name,
                    "res_id": self.id,
                },
            ]
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": "mail.compose.message",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_model": self._name,
                "default_res_ids": self.ids,
                "default_composition_mode": "comment",
                "default_partner_ids": self.partner_id.ids,
                "default_subject": self.env._(
                    "Nota de remisión electrónica %s", self.name
                ),
                "default_body": self.env._(
                    "Adjuntamos la nota de remisión electrónica %(number)s de "
                    "%(company)s.",
                    number=self.name,
                    company=self.company_id.name,
                ),
                "default_attachment_ids": attachments.ids,
            },
        }
