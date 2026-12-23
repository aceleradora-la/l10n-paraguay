# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import logging
import re
from contextlib import contextmanager
from pathlib import Path
from xml.sax.saxutils import escape

from lxml import etree
from pysifen.transmissao import TransmissaoDE
from pysifen.transmissao.config import PRODUCCION, TEST
from xsdata.formats.dataclass.serializers import XmlSerializer
from xsdata.formats.dataclass.serializers.config import SerializerConfig

from odoo import _, fields, models
from odoo.exceptions import UserError

from odoo.addons.l10n_py_edi_base.models.edi_connector import EdiTransportError
from odoo.addons.l10n_py_edi_base.services.cdc_generator import CDCGenerator
from odoo.addons.l10n_py_edi_base.services.qr_generator import QRGenerator

from ..services import event_builder, sifen_ws
from ..services.rde_builder import RDeBuilder

_logger = logging.getLogger(__name__)

# Namespace del SIFEN. El rDE debe ir en el namespace POR DEFECTO (sin prefijo);
# de lo contrario el SET rechaza con "[0100] XML con Prefijo no reconocido".
_SIFEN_NS = "http://ekuatia.set.gov.py/sifen/xsd"

# Servidor de SIFEN detenido: el pedido no se procesó (MT v150 §12.2.1)
_UNAVAILABLE = ("0161", "0162")
_CDC_DUPLICATED = "1001"
_EVENT_DUPLICATED = "4003"
# Nombre del emisor que exige el ambiente de pruebas (MT v150, D105)
TEST_ISSUER_NAME = "DE generado en ambiente de prueba - sin valor comercial ni fiscal"


class EDIConnector(models.Model):
    _inherit = "l10n_py.edi.connector"

    provider_type = fields.Selection(
        selection_add=[("sifen", "SIFEN Directo")],
        ondelete={"sifen": "cascade"},
    )

    # CSC (Código de Seguridad del Contribuyente) — necesario para el QR.
    # Lo entrega la SET y es DISTINTO por ambiente (homologación vs producción);
    # por eso vive en el conector, que ya define el ambiente.
    l10n_py_csc = fields.Char(
        string="CSC",
        help="Código de Seguridad del Contribuyente entregado por la SET. "
        "Distinto por ambiente (homologación vs producción).",
    )
    l10n_py_idcsc = fields.Char(
        string="ID CSC",
        default="0001",
        help="Identificador del CSC (ej. 0001).",
    )
    l10n_py_sifen_use_batch = fields.Boolean(
        string="Enviar por lote",
        default=True,
        help="Al enviar varios documentos juntos usa el servicio de lotes de SIFEN "
        "(hasta 50 por lote, del mismo tipo). El resultado no es inmediato: lo "
        "consulta la tarea programada. Sin marcar, se envían de a uno.",
    )

    # === Override public interface ===

    def _get_capabilities(self):
        caps = super()._get_capabilities()
        if self.provider_type == "sifen":
            caps.update(
                {
                    "batch": self.l10n_py_sifen_use_batch,
                    "async": True,
                    "events": set(event_builder.EVENT_TYPES),
                    "ruc_query": True,
                    # SIFEN rechaza iTipEmi=2 (código 1050): no hay emisión en
                    # contingencia, solo transmisión diferida dentro de 72 h
                    "contingency": False,
                    "deferred": True,
                    "preview": True,
                }
            )
        return caps

    def send_document(self, invoice_data):
        if self.provider_type != "sifen":
            return super().send_document(invoice_data)
        return self._sifen_send_document(invoice_data)

    def send_documents(self, documents_data):
        if self.provider_type != "sifen":
            return super().send_documents(documents_data)
        return self._sifen_send_documents(documents_data)

    def sign_document(self, invoice_data):
        if self.provider_type != "sifen":
            return super().sign_document(invoice_data)
        self.ensure_one()
        with self._sifen_certificate() as transmissao:
            return self._sifen_sign_document(invoice_data, transmissao)

    def send_event(self, event_type, payload):
        if self.provider_type != "sifen":
            return super().send_event(event_type, payload)
        return self._sifen_send_event(event_type, payload)

    def query_ruc(self, ruc):
        if self.provider_type != "sifen":
            return super().query_ruc(ruc)
        return self._sifen_query_ruc(ruc)

    def check_status(self, document_id):
        if self.provider_type != "sifen":
            return super().check_status(document_id)
        return self._sifen_check_status(document_id)

    def cancel_document(self, document_id, reason=""):
        if self.provider_type != "sifen":
            return super().cancel_document(document_id, reason)
        return self._sifen_send_event(
            "cancel",
            {
                "cdc": document_id,
                "motivo": reason or _("Cancelación solicitada por el emisor"),
            },
        )

    def inutilize_range(self, data):
        if self.provider_type != "sifen":
            return super().inutilize_range(data)
        return self._sifen_send_event("inutilization", data)

    def preview_document(self, invoice_data):
        if self.provider_type != "sifen":
            return super().preview_document(invoice_data)
        return self._sifen_preview_document(invoice_data)

    def preview_qr(self, invoice_data):
        if self.provider_type != "sifen":
            return super().preview_qr(invoice_data)
        return self._sifen_preview_qr(invoice_data)

    def test_connection(self):
        if self.provider_type != "sifen":
            return super().test_connection()
        return self._sifen_test_connection()

    # === Private SIFEN methods ===

    @contextmanager
    def _sifen_certificate(self):
        """Certificado de la empresa listo para firmar y para mTLS."""
        self.ensure_one()
        transmissao = self._sifen_get_transmissao_de()
        try:
            yield transmissao
        finally:
            transmissao.cleanup()

    def _sifen_request(
        self, service, root_tag, content, operation, transmissao, cdc=None
    ):
        """Llama a un servicio de SIFEN. Devuelve ``(HTTP, XML o None, cuerpo)``.

        Los errores de red se levantan como ``EdiTransportError``.
        """
        status_code, body = self._l10n_py_rest_request(
            "POST",
            sifen_ws.endpoint(self.environment, service),
            operation,
            "SIFEN",
            data=sifen_ws.envelope(root_tag, content),
            headers={
                "Content-Type": "application/xml; charset=utf-8",
                "User-Agent": "odoo-l10n-py-edi",
            },
            expect_json=False,
            cdc=cdc,
            # SIFEN puede tardar más de un minuto en contestar: un corte antes
            # de tiempo deja el envío en estado incierto
            timeout=max(self.timeout or 0, 90),
            cert=transmissao._get_cert_files(),
        )
        return status_code, sifen_ws.parse(body), body

    @staticmethod
    def _sifen_sign(root, transmissao):
        cert_path, key_path = transmissao._get_cert_files()
        return sifen_ws.sign(
            root, Path(key_path).read_bytes(), Path(cert_path).read_bytes()
        )

    def _sifen_sign_rde(self, rde, transmissao):
        root = etree.fromstring(self._sifen_serialize_rde(rde).encode("utf-8"))
        return self._sifen_sign(root, transmissao)

    def _sifen_sign_document(self, invoice_data, transmissao):
        """``{"cdc", "xml", "qr"}`` del DE firmado, listo para transmitir.

        El dCarQR vive en gCamFuFD, FUERA del <DE> firmado, por lo que
        inyectarlo no invalida la firma. Un documento con transmisión diferida
        trae ``xmlFirmado``: se envía ese mismo XML, que es el del KuDE que ya
        tiene el cliente.
        """
        signed_xml = invoice_data.get("xmlFirmado")
        if signed_xml:
            root = etree.fromstring(signed_xml.encode("utf-8"))
            return {
                "cdc": sifen_ws.nodes(root, "DE")[0].get("Id"),
                "xml": signed_xml,
                "qr": sifen_ws.text(root, "dCarQR") or False,
            }
        if int(invoice_data.get("tipoEmision") or 1) == 2:
            raise UserError(
                _(
                    "SIFEN todavía no admite la emisión en contingencia (código "
                    "1050). Cambie el tipo de emisión a Normal: si SIFEN no está "
                    "disponible, el documento se puede transmitir hasta 72 horas "
                    "después de la firma."
                )
            )
        rde = self._sifen_build_rde(invoice_data)
        signed_xml = self._sifen_sign_rde(rde, transmissao)
        qr_link = self._sifen_qr_link_from_signed(signed_xml)
        if qr_link:
            signed_xml = self._sifen_inject_dcarqr(signed_xml, qr_link)
        return {"cdc": rde.DE.Id, "xml": signed_xml, "qr": qr_link}

    def _sifen_send_document(self, invoice_data):
        """Firma el DE y lo transmite por el servicio síncrono."""
        with self._sifen_certificate() as transmissao:
            try:
                document = self._sifen_sign_document(invoice_data, transmissao)
            except Exception as e:  # noqa: BLE001 - no se llegó a transmitir
                return self._sifen_sign_error(e)
            return self._sifen_send_signed(document, transmissao)

    def _sifen_sign_error(self, error):
        if not isinstance(error, UserError):
            _logger.exception("No se pudo firmar el DE")
        return self._error_result(str(error), retryable=False)

    def _sifen_send_signed(self, document, transmissao):
        cdc = document["cdc"]
        try:
            status_code, root, body = self._sifen_request(
                "recibe",
                "rEnviDe",
                f"<xDE>{sifen_ws.strip_declaration(document['xml'])}</xDE>",
                "send",
                transmissao,
                cdc=cdc,
            )
        except EdiTransportError as e:
            return self._l10n_py_transport_result(e, e.code, pending=document)
        if root is None or not sifen_ws.messages(root):
            return self._sifen_unexpected_response(status_code, body)
        return self._sifen_document_result(
            root, document, sifen_ws.text(root, "dFecProc"), transmissao
        )

    def _sifen_unexpected_response(self, status_code, body, query=False):
        """Respuesta sin resultado de SIFEN (SOAP Fault, página de error...).

        En una consulta nunca es un rechazo: no dice nada del documento.
        """
        detail = body.decode("utf-8", "replace")[:500] if body else ""
        message = _("Respuesta inesperada de SIFEN (HTTP %(status)s): %(detail)s") % {
            "status": status_code,
            "detail": detail,
        }
        if query:
            return self._error_result(message, raw=detail)
        return self._l10n_py_http_result(status_code, [("", message)], raw=detail)

    def _sifen_document_result(self, node, document, processed_at, transmissao):
        """Resultado de un DE a partir de su protocolo de procesamiento
        (rProtDe del envío síncrono o gResProcLote del lote)."""
        messages = sifen_ws.messages(node)
        codes = [code for code, _message in messages]
        errors = [(code, message, "sifen") for code, message in messages]
        if any(code in _UNAVAILABLE for code in codes):
            return self._make_result("error", errors=errors, retryable=True)
        status = sifen_ws.status(sifen_ws.text(node, "dEstRes"))
        if status == "rejected" and _CDC_DUPLICATED in codes:
            # El CDC lleva un código aleatorio: si SIFEN ya lo tiene, es este
            # mismo documento, aprobado en un intento anterior sin respuesta
            result = self._sifen_query_document(document["cdc"], transmissao)
            if result["status"] == "accepted":
                result["result"]["deList"][0].update(
                    {k: document[k] for k in ("xml", "qr") if document.get(k)}
                )
                return result
        doc = dict(
            document,
            status=status,
            code=codes[0] if codes else "",
            message="\n".join(f"[{code}] {message}" for code, message in messages),
        )
        if status != "rejected":
            doc["protocol"] = sifen_ws.text(node, "dProtAut")
            doc["approval_date"] = processed_at
        return self._make_result(
            status, documents=[doc], errors=errors if status != "accepted" else []
        )

    # --- Lotes

    def _sifen_send_documents(self, documents_data):
        """Envía por lotes: un tipo de documento por lote y hasta 50 DE.

        Un documento que queda solo va por el servicio síncrono, que contesta
        en el momento.
        """
        results = [None] * len(documents_data)
        groups = {}
        with self._sifen_certificate() as transmissao:
            for index, data in enumerate(documents_data):
                try:
                    document = self._sifen_sign_document(data, transmissao)
                except Exception as e:  # noqa: BLE001 - no se llegó a transmitir
                    results[index] = self._sifen_sign_error(e)
                    continue
                # posiciones 1-2 del CDC: tipo de documento
                groups.setdefault(document["cdc"][:2], []).append((index, document))
            for items in groups.values():
                for lot, zipped in sifen_ws.split_lots(items, lambda i: i[1]["xml"]):
                    try:
                        if len(lot) == 1:
                            sent = [self._sifen_send_signed(lot[0][1], transmissao)]
                        else:
                            sent = self._sifen_send_lot(
                                [document for _index, document in lot],
                                zipped,
                                transmissao,
                            )
                    except Exception as e:  # noqa: BLE001 - no afecta a otros lotes
                        _logger.exception("Error enviando un lote a SIFEN")
                        sent = [
                            self._l10n_py_transport_result(
                                EdiTransportError(str(e), uncertain=True),
                                "SIFEN",
                                pending=document,
                            )
                            for _index, document in lot
                        ]
                    for (index, _document), result in zip(lot, sent, strict=True):
                        results[index] = result
        return results

    def _sifen_send_lot(self, documents, zipped, transmissao):
        """Transmite un lote y devuelve un resultado por documento."""
        try:
            status_code, root, body = self._sifen_request(
                "recibe_lote",
                "rEnvioLote",
                f"<xDE>{zipped}</xDE>",
                "send",
                transmissao,
            )
        except EdiTransportError as e:
            return [
                self._l10n_py_transport_result(e, e.code, pending=document)
                for document in documents
            ]
        messages = sifen_ws.messages(root) if root is not None else []
        if not messages:
            return [
                self._sifen_unexpected_response(status_code, body) for _doc in documents
            ]
        code, message = messages[0]
        lot_number = sifen_ws.text(root, "dProtConsLote")
        if code == "0300" and lot_number:
            return [
                self._make_result(
                    "processing",
                    documents=[
                        dict(
                            document,
                            code=code,
                            message=self.env._(
                                "Lote %(lot)s recibido por SIFEN; en proceso"
                            )
                            % {"lot": lot_number},
                        )
                    ],
                    batch_id=lot_number,
                )
                for document in documents
            ]
        # SIFEN no encoló el lote: ningún documento fue evaluado
        return [
            self._make_result(
                "error",
                errors=[(code, message, "sifen")],
                retryable=code in _UNAVAILABLE,
            )
            for _doc in documents
        ]

    def _sifen_inject_dcarqr(self, signed_xml, qr_link):
        """Añade gCamFuFD/dCarQR al final del rDE (después de la firma).

        Se firma sin gCamFuFD para respetar el orden DE → Signature → gCamFuFD
        del XSD; aquí se inserta el bloque justo antes de </rDE>. El '&' del
        enlace se escapa a '&amp;' (el resto de la URL no tiene caracteres XML).
        Como gCamFuFD está FUERA del <DE> firmado, no invalida la firma.
        """
        escaped = qr_link.replace("&", "&amp;")
        bloque = f"<gCamFuFD><dCarQR>{escaped}</dCarQR></gCamFuFD>"
        new_xml, count = re.subn(
            r"</((?:[\w.-]+:)?rDE)>",
            lambda m: bloque + m.group(0),
            signed_xml,
            count=1,
        )
        return new_xml if count else signed_xml

    def _sifen_preview_qr(self, invoice_data):
        """Construye CDC + dCarQR firmando localmente, SIN transmitir."""
        self.ensure_one()
        rde = self._sifen_build_rde(invoice_data)
        with self._sifen_certificate() as transmissao:
            qr_link = self._sifen_build_qr_link(rde, invoice_data, transmissao)
            return {"cdc": rde.DE.Id, "qr": qr_link}

    def _sifen_qr_values_from_signed_xml(self, signed_xml):
        """Extrae del XML FIRMADO los valores del QR.

        Lee exactamente los mismos campos que la librería oficial de la SET
        (facturacionelectronicapy-qrgen), garantizando paridad con el documento.
        """
        root = etree.fromstring(signed_xml.encode("utf-8"))

        def first(name):
            nodes = root.xpath(f"//*[local-name()='{name}']")
            return nodes[0] if nodes else None

        def text(name, default=""):
            node = first(name)
            if node is not None and node.text is not None:
                return node.text
            return default

        de = first("DE")
        nat_rec = text("iNatRec")
        return {
            "cdc": de.get("Id") if de is not None else "",
            "emission_date": text("dFeEmiDE"),
            "receptor_ruc": text("dRucRec") if nat_rec == "1" else None,
            "receptor_doc_number": (None if nat_rec == "1" else text("dNumIDRec", "0")),
            "total_operation": text("dTotGralOpe", "0"),
            "total_iva": text("dTotIVA", "0"),
            "item_count": len(root.xpath("//*[local-name()='gCamItem']")),
            "digest_value": text("DigestValue") or None,
        }

    def _sifen_qr_link_from_signed(self, signed_xml):
        """Construye el enlace dCarQR a partir de un XML ya firmado.

        Lee del XML firmado los mismos campos que la librería oficial de la SET
        (totales, receptor, ítems, DigestValue), garantizando paridad con el
        documento. Devuelve el enlace o False si falta el CSC o el digest.
        """
        if not self.l10n_py_csc or not self.l10n_py_idcsc:
            _logger.warning(
                "CSC/IdCSC no configurado en el conector EDI; se omite el QR."
            )
            return False
        vals = self._sifen_qr_values_from_signed_xml(signed_xml)
        if not vals.get("digest_value"):
            _logger.warning("No se encontró DigestValue en el XML firmado.")
            return False
        return QRGenerator.build_qr_link(
            cdc=vals["cdc"],
            emission_date=vals["emission_date"],
            digest_value=vals["digest_value"],
            idcsc=self.l10n_py_idcsc,
            csc=self.l10n_py_csc,
            total_operation=vals["total_operation"],
            total_iva=vals["total_iva"],
            item_count=vals["item_count"],
            receptor_ruc=vals["receptor_ruc"],
            receptor_doc_number=vals["receptor_doc_number"],
            is_test=self.environment != "prod",
        )

    def _sifen_build_qr_link(self, rde, invoice_data, transmissao):
        """Firma el DE y devuelve el enlace dCarQR (usado por la previsualización)."""
        try:
            signed_xml = self._sifen_sign_rde(rde, transmissao)
        except Exception as exc:
            _logger.warning("No se pudo firmar el DE para el QR: %s", exc)
            return False
        return self._sifen_qr_link_from_signed(signed_xml)

    def _sifen_serialize_rde(self, rde):
        """Serializa el rDE con el namespace SIFEN POR DEFECTO (sin prefijo).

        pysifen serializa con prefijo (ns0:), que el SET rechaza. Forzamos el
        prefijo None para obtener <rDE xmlns="...sifen/xsd">.
        """
        serializer = XmlSerializer(
            config=SerializerConfig(xml_declaration=True, encoding="UTF-8")
        )
        xml = serializer.render(rde, ns_map={None: _SIFEN_NS})
        # El rDE trae un <Signature> placeholder vacío (el binding lo exige).
        # Hay que quitarlo antes de firmar; si no, signxml AGREGA otra firma y
        # el SET rechaza con "[0140] ... más de una firma".
        xml = re.sub(
            r"<(?:[\w.-]+:)?Signature[\s>].*?</(?:[\w.-]+:)?Signature>",
            "",
            xml,
            count=1,
            flags=re.DOTALL,
        )
        # Quitar gCamFuFD antes de firmar: signxml AGREGA la firma al FINAL del
        # rDE, y el XSD exige el orden DE → Signature → gCamFuFD. Por eso se
        # firma sin gCamFuFD (queda DE, Signature) y luego se reinyecta el
        # gCamFuFD/dCarQR DESPUÉS de la firma (ver _sifen_inject_dcarqr).
        xml = re.sub(
            r"<(?:[\w.-]+:)?gCamFuFD[\s>].*?</(?:[\w.-]+:)?gCamFuFD>",
            "",
            xml,
            count=1,
            flags=re.DOTALL,
        )
        xml = re.sub(r"<(?:[\w.-]+:)?gCamFuFD\s*/>", "", xml, count=1)
        # El SET exige el schema declarado en el rDE; si no: "[0160] No se
        # informó el schema en el XML". (Son atributos del rDE, fuera del <DE>
        # firmado, así que no afectan la firma.)
        xml = re.sub(
            r"(<rDE\b[^>]*?)>",
            r'\1 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'
            r' xsi:schemaLocation="http://ekuatia.set.gov.py/sifen/xsd'
            r' siRecepDE_v150.xsd">',
            xml,
            count=1,
        )
        return xml

    # --- Consultas

    def _sifen_check_status(self, ref):
        """Estado de un DE (CDC, 44 dígitos) o de un lote (su número)."""
        ref = str(ref)
        with self._sifen_certificate() as transmissao:
            try:
                if len(ref) == 44:
                    return self._sifen_check_document(ref, transmissao)
                return self._sifen_query_lot("dProtConsLote", ref, transmissao)
            except EdiTransportError as e:
                return self._l10n_py_transport_result(e, e.code, idempotent=True)

    def _sifen_check_document(self, cdc, transmissao):
        result = self._sifen_query_document(cdc, transmissao)
        if result.get("not_found"):
            # La consulta por CDC solo conoce documentos aprobados: el DE puede
            # estar en un lote en proceso o haber sido rechazado en él
            lot = self._sifen_query_lot("dCDC", cdc, transmissao, only_cdc=cdc)
            if not lot.get("not_found"):
                # incluye el error de esta consulta: sin confirmar que no hay
                # un lote en curso no se puede dar el DE por no recibido
                return lot
        return result

    def _sifen_query_document(self, cdc, transmissao):
        """Consulta por CDC (siConsDE)."""
        status_code, root, body = self._sifen_request(
            "consulta",
            "rEnviConsDeRequest",
            f"<dCDC>{cdc}</dCDC>",
            "status",
            transmissao,
            cdc=cdc,
        )
        code = sifen_ws.text(root, "dCodRes") if root is not None else ""
        if not code:
            return self._sifen_unexpected_response(status_code, body, query=True)
        message = sifen_ws.text(root, "dMsgRes")
        if code == "0422":
            protocol, cancelled = sifen_ws.document_container(root)
            return self._make_result(
                "accepted",
                documents=[
                    {
                        "cdc": cdc,
                        "protocol": protocol,
                        "code": code,
                        "message": message,
                        "cancelled": cancelled,
                    }
                ],
            )
        result = self._error_result(message, code=code, source="sifen")
        if code == "0420":
            result["not_found"] = True
        return result

    def _sifen_query_lot(self, tag, value, transmissao, only_cdc=None):
        """Consulta de resultado de lote (siResultLoteDE), por número de lote o
        por el CDC de uno de sus documentos."""
        status_code, root, body = self._sifen_request(
            "consulta_lote",
            "rEnviConsLoteDe",
            f"<{tag}>{escape(value)}</{tag}>",
            "status",
            transmissao,
            cdc=only_cdc,
        )
        code = sifen_ws.text(root, "dCodResLot") if root is not None else ""
        if not code:
            return self._sifen_unexpected_response(status_code, body, query=True)
        message = sifen_ws.text(root, "dMsgResLot")
        if code == "0361":
            return self._make_result("processing")
        if code == "0362":
            processed_at = sifen_ws.text(root, "dFecProc")
            documents, errors = [], []
            for node in sifen_ws.nodes(root, "gResProcLote"):
                cdc = sifen_ws.text(node, "id")
                if only_cdc and cdc != only_cdc:
                    continue
                result = self._sifen_document_result(
                    node, {"cdc": cdc}, processed_at, transmissao
                )
                for document in result["result"]["deList"]:
                    documents.append(dict(document, status=result["status"]))
                # el prefijo permite separar los errores de cada documento
                errors += [
                    dict(error, message=f"[{cdc}] {error['message']}")
                    for error in result["errors"]
                ]
            if documents:
                statuses = {document["status"] for document in documents}
                return self._make_result(
                    statuses.pop() if len(statuses) == 1 else "processing",
                    documents=documents,
                    errors=errors,
                )
        result = self._error_result(message, code=code, source="sifen")
        if code not in _UNAVAILABLE:
            # 0360 lote inexistente, 0364 de más de 48 h: decide la consulta por CDC
            result["not_found"] = True
        return result

    def _sifen_query_ruc(self, ruc):
        ruc = re.sub(r"[.\s]", "", str(ruc or "")).split("-")[0].upper()
        if not re.fullmatch(r"[1-9][0-9]{1,6}[0-9A-D]", ruc):
            raise UserError(_("El RUC '%s' no es válido.") % ruc)
        with self._sifen_certificate() as transmissao:
            status_code, root, _body = self._sifen_request(
                "consulta_ruc",
                "rEnviConsRUC",
                f"<dRUCCons>{ruc}</dRUCCons>",
                "status",
                transmissao,
            )
        code = sifen_ws.text(root, "dCodRes") if root is not None else ""
        if code != "0502":
            raise UserError(
                _("SIFEN no devolvió datos del RUC %(ruc)s: %(error)s")
                % {
                    "ruc": ruc,
                    "error": f"[{code}] {sifen_ws.text(root, 'dMsgRes')}"
                    if code
                    else f"HTTP {status_code}",
                }
            )
        return {
            "ruc": sifen_ws.text(root, "dRUCCons") or ruc,
            "name": sifen_ws.text(root, "dRazCons"),
            "status": sifen_ws.text(root, "dCodEstCons"),
            "status_description": sifen_ws.text(root, "dDesEstCons"),
            "electronic": sifen_ws.text(root, "dRUCFactElec") == "S",
        }

    # --- Eventos

    def _sifen_send_event(self, event_type, payload):
        """Firma y registra un evento (siRecepEvento). Resultado normalizado."""
        self.ensure_one()
        if event_type not in event_builder.EVENT_TYPES:
            return super().send_event(event_type, payload)
        cdc = payload.get("cdc")
        # rEve/@Id: identificador propio, hasta 10 dígitos
        event_id = sifen_ws.message_id() % 9999999999 + 1
        event = event_builder.build_event(self.env, event_type, payload, event_id)
        with self._sifen_certificate() as transmissao:
            signed = self._sifen_sign(event, transmissao)
            try:
                status_code, root, body = self._sifen_request(
                    "evento",
                    "rEnviEventoDe",
                    event_builder.event_message([signed]),
                    "cancel" if event_type == "cancel" else "event",
                    transmissao,
                    cdc=cdc,
                )
            except EdiTransportError as e:
                # Cancelación sin respuesta: la resuelve la consulta del DE
                pending = {"cdc": cdc} if event_type == "cancel" else None
                return self._l10n_py_transport_result(e, e.code, pending=pending)
        messages = sifen_ws.messages(root) if root is not None else []
        if not messages:
            return self._sifen_unexpected_response(status_code, body)
        codes = [code for code, _message in messages]
        errors = [(code, message, "sifen") for code, message in messages]
        if any(code in _UNAVAILABLE for code in codes):
            return self._make_result("error", errors=errors, retryable=True)
        status = sifen_ws.status(sifen_ws.text(root, "dEstRes"))
        if event_type == "cancel" and codes == [_EVENT_DUPLICATED]:
            status = "accepted"  # ya estaba cancelado
        return self._make_result(
            status,
            documents=[
                {
                    "cdc": cdc,
                    "event_id": str(event_id),
                    "protocol": sifen_ws.text(root, "dProtAut"),
                    "code": codes[0],
                    "message": messages[0][1],
                }
            ],
            errors=errors if status != "accepted" else [],
        )

    def _sifen_test_connection(self):
        """Prueba la conexión mTLS consultando el RUC de la propia empresa."""
        self.ensure_one()
        try:
            data = self._sifen_query_ruc(self.company_id.l10n_py_ruc)
        except Exception as e:
            raise UserError(_("Error de conexión con SIFEN: %s") % str(e)) from e
        return self._notify(
            _("Conexión Exitosa"),
            _("SIFEN respondió por el RUC %(ruc)s: %(name)s (%(status)s).")
            % {
                "ruc": data["ruc"],
                "name": data["name"],
                "status": data["status_description"] or data["status"],
            },
        )

    # === pysifen helpers ===

    def _sifen_get_ambiente(self):
        return PRODUCCION if self.environment == "prod" else TEST

    def _sifen_get_pkcs12(self):
        return self.company_id._get_pkcs12_data()

    def _sifen_get_transmissao_de(self):
        cert, pwd = self._sifen_get_pkcs12()
        return TransmissaoDE(self._sifen_get_ambiente(), cert, pwd)

    def _sifen_preview_document(self, invoice_data):
        """Build RDe and serialize to XML without signing or sending."""
        self.ensure_one()
        rde = self._sifen_build_rde(invoice_data)
        config = SerializerConfig(pretty_print=True, xml_declaration=True)
        serializer = XmlSerializer(config=config)
        ns_map = {
            "": "http://ekuatia.set.gov.py/sifen/xsd",
            "ds": "http://www.w3.org/2000/09/xmldsig#",
        }
        return serializer.render(rde, ns_map=ns_map)

    def _sifen_build_rde(self, invoice_data):
        """Build RDe from invoice data using RDeBuilder.

        Genera el código de seguridad y la fecha UNA sola vez y los comparte
        entre el CDC y el XML (gOpeDE/dCodSeg, gDatGralOpe/dFeEmiDE); de lo
        contrario el SET rechaza con "[0160] CDC Inválido".
        """
        company = self.company_id
        company_data = self._sifen_prepare_company_data()
        doc_type = invoice_data.get("tipoDocumento", 1)
        establishment = invoice_data.get("establecimiento", "001")
        punto = invoice_data.get("punto", "001")
        numero = invoice_data.get("numero", "0000001")

        # Valores compartidos CDC <-> XML
        cod_seg = invoice_data.get("codigoSeguridadAleatorio")
        if not cod_seg or len(str(cod_seg)) != 9 or not str(cod_seg).isdigit():
            cod_seg = CDCGenerator.generate_security_code()
        invoice_data["codigoSeguridadAleatorio"] = cod_seg

        fecha = invoice_data.get("fecha")
        if not fecha:
            fecha = fields.Datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        invoice_data["fecha"] = fecha

        tipo_emision = invoice_data.get("tipoEmision", 1)

        cdc = CDCGenerator.generate(
            doc_type=doc_type,
            ruc=company.l10n_py_ruc,
            dv=company.l10n_py_dv,
            establishment=establishment,
            expedition_point=punto,
            sequence=int(numero),
            taxpayer_type=company_data.get("tipoContribuyente", "2"),
            emission_date=fecha,
            emission_type=tipo_emision,
            security_code=cod_seg,
        )
        return RDeBuilder(invoice_data, company_data, cdc).build()

    @staticmethod
    def _sifen_norm(text):
        """Normaliza para el catálogo del SET: sin acentos, MAYÚSCULAS.

        dDesDepEmi se valida contra el enum del SET (ej. "ALTO PARANA", sin
        acento); las demás descripciones también van sin acentos.
        """
        import unicodedata

        if not text:
            return ""
        nfkd = unicodedata.normalize("NFKD", str(text))
        return "".join(c for c in nfkd if not unicodedata.combining(c)).upper().strip()

    def _sifen_prepare_company_data(self):
        """Prepare company data dict for RDeBuilder."""
        company = self.company_id
        partner = company.partner_id
        # cDisEmi es opcional (minOccurs=0): si no hay distrito válido, se omite.
        distrito = company.l10n_py_district_code or None
        phone = "".join(filter(str.isdigit, partner.phone or ""))
        return {
            "ruc": company.l10n_py_ruc,
            "dv": company.l10n_py_dv,
            "tipoContribuyente": "2" if partner.is_company else "1",
            # D105: el nombre real se rechaza en el ambiente de pruebas (1263)
            "razonSocial": (
                TEST_ISSUER_NAME if self.environment == "test" else company.name
            ),
            "nombreFantasia": company.l10n_py_trade_name or company.name,
            "actividadesEconomicas": [
                {"codigo": activity.code, "descripcion": activity.name}
                for activity in company.l10n_py_economic_activity_ids
            ],
            "direccion": partner.street or "",
            "numeroCasa": (
                partner.street_number if hasattr(partner, "street_number") else "0"
            )
            or "0",
            "departamento": company.l10n_py_department_code or 1,
            "departamentoDescripcion": self._sifen_norm(
                partner.state_id.name if partner.state_id else ""
            ),
            "distrito": distrito,
            "ciudad": company.l10n_py_city_code or "",
            "ciudadDescripcion": (
                partner.city_id.l10n_py_set_name or partner.city or ""
            ),
            "telefono": phone,
            "email": partner.email or "",
        }
