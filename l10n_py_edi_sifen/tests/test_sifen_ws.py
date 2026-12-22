# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Eventos, lotes, consultas y transmisión diferida contra un SIFEN simulado.

Se reemplaza solo la salida HTTP: los pedidos se validan contra los XSD de la
DNIT (los que distribuye la librería ``sifen``) y las firmas se verifican.
"""

import base64
import hashlib
import io
import zipfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

import pysifen
import requests
from lxml import etree
from signxml import XMLVerifier

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests.common import tagged
from odoo.tools import mute_logger

from odoo.addons.l10n_py_edi_base.tests.common import L10nPyEdiCommon

from ..services import event_builder, sifen_ws
from . import test_sifen_documents

_XSD_DIR = Path(pysifen.__path__[0]) / "de" / "schemas" / "v150"
_NS = {"s": sifen_ws.NS}
_CDC = "01800094017001001000000112026091512345678901"


class FakeSifen:
    """Contesta por servicio con las respuestas encoladas en ``answers``."""

    def __init__(self):
        self.calls = []
        self.answers = {}

    def answer(self, service, content, status_code=200):
        self.answers.setdefault(service, []).append((content, status_code))

    def request(self, method, url, data=None, cert=None, **kwargs):
        service = next(k for k, path in sifen_ws._PATHS.items() if url.endswith(path))
        body = etree.fromstring(data)[1][0]
        self.calls.append((service, body, url))
        assert all(Path(path).exists() for path in cert), "mTLS sin certificado"
        queue = self.answers[service]
        content, status_code = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(content, Exception):
            raise content
        if callable(content):
            content = content(body)
        response = requests.Response()
        response.status_code = status_code
        response._content = (
            f'<env:Envelope xmlns:env="{sifen_ws.SOAP_NS}"><env:Header/><env:Body>'
            f'<ns2:r xmlns:ns2="{sifen_ws.NS}">{content}</ns2:r>'
            "</env:Body></env:Envelope>"
        ).encode()
        return response

    def bodies(self, service):
        return [body for name, body, _url in self.calls if name == service]


def _protocol(status, code, message, extra=""):
    return (
        "<ns2:rProtDe><ns2:dFecProc>2026-12-22T10:00:00-03:00</ns2:dFecProc>"
        f"<ns2:dEstRes>{status}</ns2:dEstRes>{extra}<ns2:gResProc>"
        f"<ns2:dCodRes>{code}</ns2:dCodRes><ns2:dMsgRes>{message}</ns2:dMsgRes>"
        "</ns2:gResProc></ns2:rProtDe>"
    )


def _approved(protocol="123"):
    return _protocol(
        "Aprobado",
        "0260",
        "Autorización del DE satisfactoria",
        f"<ns2:dProtAut>{protocol}</ns2:dProtAut>",
    )


def _event(status, code, message, extra=""):
    return (
        "<ns2:dFecProc>2026-12-22T10:00:00-03:00</ns2:dFecProc><ns2:gResProcEVe>"
        f"<ns2:dEstRes>{status}</ns2:dEstRes>{extra}<ns2:id>1</ns2:id><ns2:gResProc>"
        f"<ns2:dCodRes>{code}</ns2:dCodRes><ns2:dMsgRes>{message}</ns2:dMsgRes>"
        "</ns2:gResProc></ns2:gResProcEVe>"
    )


def _simple(code, message, extra="", suffix=""):
    return (
        f"<ns2:dCodRes{suffix}>{code}</ns2:dCodRes{suffix}>"
        f"<ns2:dMsgRes{suffix}>{message}</ns2:dMsgRes{suffix}>{extra}"
    )


def _lot_document(cdc, status, code, message, protocol=""):
    protocol = protocol and f"<ns2:dProtAut>{protocol}</ns2:dProtAut>"
    return (
        f"<ns2:gResProcLote><ns2:id>{cdc}</ns2:id><ns2:dEstRes>{status}</ns2:dEstRes>"
        f"{protocol}<ns2:gResProc><ns2:dCodRes>{code}</ns2:dCodRes>"
        f"<ns2:dMsgRes>{message}</ns2:dMsgRes></ns2:gResProc></ns2:gResProcLote>"
    )


_EVENT_OK = _event(
    "Aprobado",
    "0600",
    "Evento registrado correctamente",
    "<ns2:dProtAut>777</ns2:dProtAut>",
)
_NOT_FOUND = _simple("0420", "Documento No Existe en SIFEN o ha sido Rechazado")
_LOT_OK = _simple(
    "0300", "Lote recibido con éxito", "<ns2:dProtConsLote>9001</ns2:dProtConsLote>"
)
_LOT_UNKNOWN = _simple("0360", "Número de lote inexistente", suffix="Lot")


@tagged("post_install", "-at_install")
class TestSifenWs(L10nPyEdiCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company.partner_id.write(
            {
                "l10n_py_ruc": cls.company.l10n_py_ruc,
                "phone": "021 555 555",
                "email": "empresa@test.com.py",
                "state_id": cls.env.ref("l10n_py_base.state_py_presidente_hayes").id,
                "city_id": cls.env.ref("l10n_py_base.city_py_15_02").id,
                "is_company": True,
            }
        )
        cls.company.write(
            {
                "l10n_py_certificate": (
                    test_sifen_documents.TestSifenDocuments._create_certificate()
                ),
                "l10n_py_certificate_password": "test",
                "l10n_py_edi_auto_contingency": False,
            }
        )
        cls.connector = cls.env["l10n_py.edi.connector"].create(
            {
                "name": "SIFEN",
                "company_id": cls.company.id,
                "provider_type": "sifen",
                "environment": "test",
                "l10n_py_csc": "ABCD0000000000000000000000000000",
            }
        )
        cls.event_schema = etree.XMLSchema(
            etree.parse((_XSD_DIR / "WS_SiRecepEvento_v150.xsd").as_posix())
        )
        cls.de_schema = etree.XMLSchema(
            etree.parse((_XSD_DIR / "siRecepDE_v150.xsd").as_posix())
        )

    def setUp(self):
        super().setUp()
        # el log de operaciones escribe un ERROR por cada falla simulada
        self.enterContext(
            mute_logger("odoo.addons.l10n_py_edi_base.models.l10n_py_edi_log")
        )
        self.sifen = FakeSifen()
        patcher = mock.patch("requests.request", self.sifen.request)
        patcher.start()
        self.addCleanup(patcher.stop)

    # ------------------------------------------------------------ helpers
    def _verify(self, element):
        """Verifica la firma sin sacar el elemento del mensaje: el resumen no
        puede depender de los namespaces del sobre SOAP."""
        digest = hashlib.sha256(
            etree.tostring(
                next(child for child in element if child.get("Id")),
                method="c14n",
                exclusive=True,
            )
        ).digest()
        self.assertEqual(
            base64.b64encode(digest).decode(),
            element.findtext(".//{http://www.w3.org/2000/09/xmldsig#}DigestValue"),
        )
        cert = element.findtext(
            ".//{http://www.w3.org/2000/09/xmldsig#}X509Certificate"
        )
        pem = f"-----BEGIN CERTIFICATE-----\n{cert.strip()}\n-----END CERTIFICATE-----"
        return XMLVerifier().verify(
            element, x509_cert=pem, id_attribute="Id", expect_references=1
        )

    def _sent_event(self, group):
        body = self.sifen.bodies("evento")[-1]
        self.event_schema.validate(body)
        self.assertFalse(self.event_schema.error_log, etree.tostring(body))
        event = body.find(".//s:rGesEve", _NS)
        verified = self._verify(event)
        self.assertEqual(etree.QName(verified.signed_xml).localname, "rEve")
        self.assertNotIn(b"ds:", etree.tostring(event), "SIFEN no admite prefijos")
        node = event.find(f".//s:{group}", _NS)
        return {etree.QName(child).localname: child.text for child in node}

    def _send_event(self, event_type, **vals):
        event = self.env["l10n_py.edi.event"].create(
            {
                "event_type": event_type,
                "cdc": _CDC,
                "company_id": self.company.id,
                **vals,
            }
        )
        event.action_send()
        return event

    def _accepted_move(self):
        self.sifen.answer("recibe", _approved())
        move = self._create_invoice()
        move.action_send_edi()
        self.assertEqual(move.l10n_py_edi_status, "accepted")
        return move

    def _lot_xmls(self, body):
        with zipfile.ZipFile(
            io.BytesIO(base64.b64decode(body.findtext("s:xDE", None, _NS)))
        ) as archive:
            self.assertEqual(len(archive.namelist()), 1)
            root = etree.fromstring(archive.read(archive.namelist()[0]))
        self.assertEqual(root.tag, "rLoteDE")
        return list(root)

    # ------------------------------------------------------------- envío
    def test_send_document(self):
        move = self._accepted_move()
        self.assertEqual(move.l10n_py_edi_protocol, "123")
        self.assertEqual(
            fields.Datetime.to_string(move.l10n_py_edi_approval_date),
            "2026-12-22 13:00:00",
        )
        sent = self.sifen.bodies("recibe")[0].find(".//s:rDE", _NS)
        self.de_schema.assertValid(etree.fromstring(etree.tostring(sent)))
        self.assertEqual(sent.find("s:DE", _NS).get("Id"), move.l10n_py_cdc)
        self._verify(sent)
        self.assertTrue(self.sifen.calls[0][2].startswith("https://sifen-test."))

    def test_send_document_with_observation(self):
        self.sifen.answer(
            "recibe",
            _protocol(
                "Aprobado con observación",
                "1005",
                "Transmisión extemporánea del DE",
                "<ns2:dProtAut>9</ns2:dProtAut>",
            ),
        )
        move = self._create_invoice()
        move.action_send_edi()
        self.assertEqual(move.l10n_py_edi_status, "accepted_obs")
        self.assertIn("1005", move.l10n_py_edi_errors)

    def test_send_document_rejected_with_http_400(self):
        self.sifen.answer("recibe", _protocol("Rechazado", "1000", "CDC"), 400)
        move = self._create_invoice()
        move._l10n_py_edi_send()
        self.assertEqual(move.l10n_py_edi_status, "rejected")
        self.assertIn("[SIFEN] 1000: CDC", move.l10n_py_edi_errors)

    def test_unavailable_is_retryable(self):
        self.sifen.answer("recibe", _protocol("Rechazado", "0161", "Servidor detenido"))
        move = self._create_invoice()
        move._l10n_py_edi_send()
        self.assertEqual(move.l10n_py_edi_status, "error")
        self.assertTrue(move.l10n_py_edi_retryable)

    def test_timeout_is_resolved_by_cdc(self):
        """Sin respuesta: no se reenvía, se pregunta por el documento."""
        self.sifen.answer("recibe", requests.exceptions.ReadTimeout())
        move = self._create_invoice()
        move._l10n_py_edi_send()
        self.assertEqual(move.l10n_py_edi_status, "processing")
        self.assertEqual(len(move.l10n_py_cdc), 44)
        # aprobado
        self.sifen.answer(
            "consulta",
            _simple(
                "0422",
                "CDC encontrado",
                "<ns2:xContenDE>&lt;rDE/&gt;&lt;dProtAut&gt;55&lt;/dProtAut&gt;"
                "</ns2:xContenDE>",
            ),
        )
        move.action_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "accepted")
        self.assertEqual(move.l10n_py_edi_protocol, "55")

    def test_timeout_never_received(self):
        self.sifen.answer("recibe", requests.exceptions.ReadTimeout())
        move = self._create_invoice()
        move._l10n_py_edi_send()
        self.sifen.answer("consulta", _NOT_FOUND)
        # sin poder descartar un lote en curso sigue pendiente
        self.sifen.answer("consulta_lote", "", 503)
        self.sifen.answer("consulta_lote", "", 400)
        self.sifen.answer("consulta_lote", _simple("0361", "En proceso", suffix="Lot"))
        self.sifen.answer("consulta_lote", _LOT_UNKNOWN)
        for _i in range(3):
            move.action_check_edi_status()
            self.assertEqual(move.l10n_py_edi_status, "processing")
        move.action_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "error")
        self.assertTrue(move.l10n_py_edi_retryable)

    def test_duplicated_cdc_was_already_approved(self):
        self.sifen.answer("recibe", _protocol("Rechazado", "1001", "CDC duplicado"))
        self.sifen.answer("consulta", _simple("0422", "CDC encontrado"))
        move = self._create_invoice()
        move._l10n_py_edi_send()
        self.assertEqual(move.l10n_py_edi_status, "accepted")
        self.assertTrue(move.l10n_py_edi_xml)

    # ------------------------------------------------------------- lotes
    def test_lot(self):
        self.sifen.answer("recibe_lote", _LOT_OK)
        moves = self.env["account.move"].union(
            *(self._create_invoice() for _i in range(3))
        )
        moves._l10n_py_edi_send()
        self.assertEqual(set(moves.mapped("l10n_py_edi_status")), {"processing"})
        self.assertEqual(set(moves.mapped("l10n_py_edi_batch_id")), {"9001"})
        self.assertFalse(self.sifen.bodies("recibe"))
        sent = self._lot_xmls(self.sifen.bodies("recibe_lote")[0])
        self.assertEqual(
            [rde.find("s:DE", _NS).get("Id") for rde in sent],
            moves.mapped("l10n_py_cdc"),
        )
        for rde in sent:
            self.de_schema.assertValid(etree.fromstring(etree.tostring(rde)))
            self._verify(rde)
        # en proceso, y después un resultado por documento
        self.sifen.answer("consulta_lote", _simple("0361", "En proceso", suffix="Lot"))
        self.sifen.answer(
            "consulta_lote",
            "<ns2:dFecProc>2026-12-22T11:00:00-03:00</ns2:dFecProc>"
            + _simple("0362", "Procesamiento de lote concluido", suffix="Lot")
            + _lot_document(moves[0].l10n_py_cdc, "Aprobado", "0260", "ok", "1")
            + _lot_document(
                moves[1].l10n_py_cdc, "Aprobado con observación", "1005", "tarde", "2"
            )
            + _lot_document(moves[2].l10n_py_cdc, "Rechazado", "1252", "timbrado"),
        )
        self.env["account.move"]._cron_check_edi_status()
        self.assertEqual(set(moves.mapped("l10n_py_edi_status")), {"processing"})
        self.assertEqual(
            len(self.sifen.bodies("consulta_lote")), 1, "una consulta por lote"
        )
        self.env["account.move"]._cron_check_edi_status()
        self.assertEqual(
            moves.mapped("l10n_py_edi_status"), ["accepted", "accepted_obs", "rejected"]
        )
        self.assertEqual(moves.mapped("l10n_py_edi_protocol"), ["1", "2", False])
        self.assertIn("1252", moves[2].l10n_py_edi_errors)
        self.assertNotIn("1005", moves[2].l10n_py_edi_errors)
        self.assertTrue(all(moves.mapped("l10n_py_edi_xml")))
        # corregido y reenviado solo: el lote viejo ya no se consulta
        self.sifen.answer("recibe", requests.exceptions.ReadTimeout())
        moves[2]._l10n_py_edi_send()
        self.assertFalse(moves[2].l10n_py_edi_batch_id)

    def test_lot_by_document_type_and_size(self):
        """Un lote lleva un solo tipo de documento y hasta 50."""
        documents = [
            {"cdc": f"{kind:02d}{i:042d}", "xml": f"<rDE>{i}</rDE>", "qr": False}
            for kind, count in ((1, 101), (5, 1), (7, 2))
            for i in range(count)
        ]
        self.sifen.answer("recibe_lote", _LOT_OK)
        self.sifen.answer("recibe", _approved())
        queue = iter(documents)
        with mock.patch.object(
            type(self.connector),
            "_sifen_sign_document",
            lambda connector, data, transmissao: next(queue),
        ):
            results = self.connector.send_documents([{}] * len(documents))
        self.assertEqual(
            [
                len(self._lot_xmls(body)) if service == "recibe_lote" else service
                for service, body, _url in self.sifen.calls
            ],
            # 101 facturas = 50 + 50 + 1; el que queda solo va por el síncrono
            [50, 50, "recibe", "recibe", 2],
        )
        self.assertEqual(
            [r["result"]["deList"][0]["cdc"] for r in results],
            [d["cdc"] for d in documents],
        )

    def test_lot_split_by_bytes(self):
        with mock.patch.object(sifen_ws, "LOT_MAX_BYTES", 500):
            lots = sifen_ws.split_lots(
                list(range(40)),
                lambda i: f"<a>{hashlib.sha256(str(i).encode()).hexdigest()}</a>",
            )
        self.assertGreater(len(lots), 1)
        self.assertEqual([i for lot, _zip in lots for i in lot], list(range(40)))

    def test_lot_not_queued(self):
        self.sifen.answer("recibe_lote", _simple("0301", "Lote no encolado"))
        moves = self._create_invoice() | self._create_invoice()
        moves._l10n_py_edi_send()
        self.assertEqual(set(moves.mapped("l10n_py_edi_status")), {"error"})
        self.assertEqual(moves.mapped("l10n_py_edi_retryable"), [False, False])
        self.assertIn("0301", moves[0].l10n_py_edi_errors)

    def test_lot_timeout_waits_for_the_query(self):
        self.sifen.answer("recibe_lote", requests.exceptions.ReadTimeout())
        moves = self._create_invoice() | self._create_invoice()
        moves._l10n_py_edi_send()
        self.assertEqual(set(moves.mapped("l10n_py_edi_status")), {"processing"})
        self.sifen.answer("consulta", _NOT_FOUND)
        self.sifen.answer(
            "consulta_lote",
            lambda body: "<ns2:dFecProc>2026-12-22T11:00:00-03:00</ns2:dFecProc>"
            + _simple("0362", "Concluido", suffix="Lot")
            + _lot_document(moves[0].l10n_py_cdc, "Aprobado", "0260", "ok", "1")
            + _lot_document(moves[1].l10n_py_cdc, "Aprobado", "0260", "ok", "2"),
        )
        self.env["account.move"]._cron_check_edi_status()
        self.assertEqual(moves.mapped("l10n_py_edi_protocol"), ["1", "2"])

    def test_expired_lot_falls_back_to_cdc(self):
        self.sifen.answer("recibe_lote", _LOT_OK)
        moves = self._create_invoice() | self._create_invoice()
        moves._l10n_py_edi_send()
        self.sifen.answer("consulta_lote", _simple("0364", "Más de 48 h", suffix="Lot"))
        self.sifen.answer("consulta", _simple("0422", "CDC encontrado"))
        moves.action_check_edi_status()
        self.assertEqual(set(moves.mapped("l10n_py_edi_status")), {"accepted"})

    def test_batch_can_be_disabled(self):
        self.connector.l10n_py_sifen_use_batch = False
        self.sifen.answer("recibe", _approved())
        moves = self._create_invoice() | self._create_invoice()
        moves._l10n_py_edi_send()
        self.assertEqual(len(self.sifen.bodies("recibe")), 2)
        self.assertEqual(set(moves.mapped("l10n_py_edi_status")), {"accepted"})

    # ----------------------------------------------------------- eventos
    def test_cancel(self):
        move = self._accepted_move()
        move.l10n_py_edi_approval_date = fields.Datetime.now()
        self.sifen.answer("evento", _EVENT_OK)
        event = move.action_cancel_edi("Datos erróneos")
        self.assertEqual(move.l10n_py_edi_status, "cancelled")
        self.assertEqual((event.protocol, event.response_code), ("777", "0600"))
        self.assertTrue(event.event_number)
        self.assertEqual(
            self._sent_event("rGeVeCan"),
            {"Id": move.l10n_py_cdc, "mOtEve": "Datos erróneos"},
        )

    def test_cancel_without_answer(self):
        move = self._accepted_move()
        move.l10n_py_edi_approval_date = fields.Datetime.now()
        self.sifen.answer("evento", requests.exceptions.ReadTimeout())
        event = move.action_cancel_edi("Datos erróneos")
        self.assertEqual((move.l10n_py_edi_status, event.state), ("to_cancel", "sent"))
        found = "<ns2:xContenDE>{}</ns2:xContenDE>"
        self.sifen.answer(
            "consulta", _simple("0422", "ok", found.format("&lt;rDE/&gt;"))
        )
        self.sifen.answer(
            "consulta",
            _simple("0422", "ok", found.format("<xContEv><rGeVeCan/></xContEv>")),
        )
        move.action_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "to_cancel")
        move.action_check_edi_status()
        self.assertEqual(
            (move.l10n_py_edi_status, event.state), ("cancelled", "accepted")
        )

    def test_cancel_rejected_and_repeated(self):
        move = self._accepted_move()
        move.l10n_py_edi_approval_date = fields.Datetime.now()
        self.sifen.answer("evento", _event("Rechazado", "4009", "Plazo vencido"), 400)
        self.sifen.answer("evento", _event("Rechazado", "4003", "Mismo evento"))
        with self.assertRaisesRegex(UserError, "4009"):
            move.action_cancel_edi("Datos erróneos")
        self.assertEqual(move.l10n_py_edi_status, "accepted")
        move.action_cancel_edi("Datos erróneos")
        self.assertEqual(move.l10n_py_edi_status, "cancelled")

    def test_inutilization(self):
        self.sifen.answer("evento", _EVENT_OK)
        result = self.connector.inutilize_range(
            {
                "timbrado": "12345678",
                "establecimiento": "001",
                "punto": "002",
                "numeroDesde": "0000010",
                "numeroHasta": "0000020",
                "tipoDocumento": 7,
                "motivo": "Salto de numeración",
            }
        )
        self.assertTrue(result["success"])
        values = self._sent_event("rGeVeInu")
        self.assertEqual((values["dNumFin"], values["iTiDE"]), ("0000020", "7"))

    def test_nomination_taxpayer(self):
        self.sifen.answer("evento", _EVENT_OK)
        event = self._send_event(
            "nomination",
            partner_id=self.partner_contribuyente.id,
            reason="Se identifica al receptor",
        )
        self.assertEqual(event.state, "accepted")
        values = self._sent_event("rGEveNom")
        self.assertEqual(
            (values["iNatRec"], values["iTiOpe"], values["dRucRec"], values["dDVRec"]),
            ("1", "1", "80028061", "0"),
        )
        self.assertEqual(values["iTiContRec"], "2")
        self.assertNotIn("iTipIDRec", values)
        self.assertIn("dNumCasRec", values)

    def test_nomination_with_address(self):
        self.partner_contribuyente.write(
            {
                "state_id": self.env.ref("l10n_py_base.state_py_presidente_hayes").id,
                "city_id": self.env.ref("l10n_py_base.city_py_15_02").id,
                "phone": "(021) 555-555",
                "email": "cliente@test.com.py",
            }
        )
        self.sifen.answer("evento", _EVENT_OK)
        self._send_event(
            "nomination",
            partner_id=self.partner_contribuyente.id,
            reason="Se identifica al receptor",
        )
        values = self._sent_event("rGEveNom")
        self.assertEqual(values["cDepRec"], "15")
        self.assertTrue(values["dDesDepRec"] and values["dDesCiuRec"])
        self.assertEqual(values["dTelRec"], "021555555")
        self.assertEqual(values["dEmailRec"], "cliente@test.com.py")

    def test_nomination_foreign(self):
        self.sifen.answer("evento", _EVENT_OK)
        self._send_event(
            "nomination",
            partner_id=self.partner_extranjero.id,
            reason="Se identifica al receptor",
        )
        values = self._sent_event("rGEveNom")
        self.assertEqual(
            (values["iTiOpe"], values["cPaisRec"], values["dDTipIDRec"]),
            ("4", "USA", "Pasaporte"),
        )
        self.assertEqual(values["dDirRec"], "5th Avenue 100")
        self.assertNotIn("dRucRec", values)

    def test_nomination_other_document(self):
        self.partner_extranjero.l10n_py_doc_type = "9"
        self.sifen.answer("evento", _EVENT_OK)
        self._send_event(
            "nomination",
            partner_id=self.partner_extranjero.id,
            reason="Se identifica al receptor",
        )
        self.assertEqual(self._sent_event("rGEveNom")["dDTipIDRec"], "Otro documento")

    def test_nomination_needs_an_identified_receiver(self):
        self.partner_innominado.l10n_py_doc_type = "5"
        with self.assertRaisesRegex(UserError, "innominado"):
            self._send_event(
                "nomination",
                partner_id=self.partner_innominado.id,
                reason="Se identifica al receptor",
            )
        self.partner_extranjero.street = False
        with self.assertRaisesRegex(UserError, "dirección"):
            self._send_event(
                "nomination",
                partner_id=self.partner_extranjero.id,
                reason="Se identifica al receptor",
            )
        self.assertFalse(self.sifen.calls)

    def test_receiver_events(self):
        self.sifen.answer("evento", _EVENT_OK)
        dates = {
            "issue_date": "2026-12-20 03:00:00",
            "receipt_date": "2026-12-21 15:30:00",
        }
        self._send_event("receipt_notification", total_pyg=110000, **dates)
        values = self._sent_event("rGeVeNotRec")
        self.assertEqual(values["dFecEmi"], "2026-12-20T00:00:00")
        self.assertEqual(values["dFecRecep"], "2026-12-21T12:30:00")
        self.assertEqual(values["dTotalGs"], "110000")
        self.assertEqual(values["dRucRec"], self.company.l10n_py_ruc)
        self._send_event("receipt_conformity", conformity_type="1", **dates)
        self.assertEqual(self._sent_event("rGeVeConf"), {"Id": _CDC, "iTipConf": "1"})
        self._send_event("receipt_conformity", conformity_type="2", **dates)
        self.assertIn("dFecRecep", self._sent_event("rGeVeConf"))
        self._send_event("receipt_disconformity", reason="Importe incorrecto")
        self.assertEqual(
            self._sent_event("rGeVeDisconf")["mOtEve"], "Importe incorrecto"
        )
        self._send_event("receipt_unknown", reason="No es de esta empresa", **dates)
        values = self._sent_event("rGeVeDescon")
        self.assertEqual(values["mOtEve"], "No es de esta empresa")
        self.assertEqual(values["iTipRec"], "1")

    def test_event_signature_is_in_paraguay_time(self):
        event = event_builder.build_event(
            self.env, "cancel", {"cdc": _CDC, "motivo": "Motivo válido"}, 1
        )
        signed_at = fields.Datetime.to_datetime(
            event.findtext(".//s:dFecFirma", None, _NS).replace("T", " ")
        )
        self.assertLess(
            abs(signed_at + timedelta(hours=3) - fields.Datetime.now()),
            timedelta(minutes=1),
        )

    # --------------------------------------------------------------- RUC
    def test_query_ruc(self):
        self.sifen.answer(
            "consulta_ruc",
            _simple(
                "0502",
                "RUC encontrado",
                "<ns2:xContRUC><ns2:dRUCCons>80028061</ns2:dRUCCons>"
                "<ns2:dRazCons>CLIENTE SA</ns2:dRazCons>"
                "<ns2:dCodEstCons>ACT</ns2:dCodEstCons>"
                "<ns2:dDesEstCons>ACTIVO</ns2:dDesEstCons>"
                "<ns2:dRUCFactElec>S</ns2:dRUCFactElec></ns2:xContRUC>",
            ),
        )
        self.sifen.answer("consulta_ruc", _simple("0500", "RUC no existe"))
        data = self.connector.query_ruc("80028061-0")
        self.assertEqual((data["name"], data["status"]), ("CLIENTE SA", "ACT"))
        self.assertTrue(data["electronic"])
        with self.assertRaisesRegex(UserError, "0500"):
            self.connector.query_ruc("80028061")

    # ---------------------------------------------- transmisión diferida
    def test_contingency_emission_type_is_not_sent(self):
        move = self._create_invoice(l10n_py_emission_type="2")
        move._l10n_py_edi_send()
        self.assertEqual(move.l10n_py_edi_status, "error")
        self.assertIn("1050", move.l10n_py_edi_errors)
        self.assertFalse(self.sifen.calls)

    def _defer(self, move):
        self.env["l10n_py.edi.contingency.wizard"].with_context(
            active_ids=move.ids
        ).create({"motive": "Sin conexión"}).action_confirm()

    def test_deferred_transmission_sends_the_same_xml(self):
        move = self._create_invoice()
        self._defer(move)
        self.assertFalse(self.sifen.calls)
        self.assertTrue(move.l10n_py_edi_deferred)
        self.assertEqual(
            (move.l10n_py_edi_status, move.l10n_py_emission_type), ("to_send", "1")
        )
        self.assertTrue(move.l10n_py_qr_code and move.l10n_py_kude_pdf)
        signed, cdc = move.l10n_py_edi_xml, move.l10n_py_cdc
        # el contacto cambia mientras tanto: el DE ya emitido no
        move.partner_id.name = "Otro Nombre SA"
        self.sifen.answer(
            "recibe", requests.exceptions.ConnectTimeout("ConnectTimeoutError")
        )
        self.sifen.answer("recibe", _approved())
        self.env["account.move"]._cron_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "error")
        self.assertTrue(move.l10n_py_edi_deferred)
        self.env["account.move"]._cron_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "accepted")
        self.assertFalse(move.l10n_py_edi_deferred)
        self.assertEqual((move.l10n_py_edi_xml, move.l10n_py_cdc), (signed, cdc))
        sent = self.sifen.bodies("recibe")[-1].find(".//s:rDE", _NS)
        self.assertEqual(sent.find("s:DE", _NS).get("Id"), cdc)
        self.assertNotIn(b"Otro Nombre", etree.tostring(sent))

    def test_automatic_deferral(self):
        self.company.l10n_py_edi_auto_contingency = True
        self.sifen.answer("recibe", requests.exceptions.ConnectTimeout())
        move = self._create_invoice()
        move._l10n_py_edi_send()
        self.assertTrue(move.l10n_py_edi_deferred)
        self.assertEqual(move.l10n_py_edi_status, "to_send")
        # sin respuesta después de enviar no se difiere: SIFEN pudo recibirlo
        self.sifen.answers["recibe"] = [(requests.exceptions.ReadTimeout(), 200)]
        other = self._create_invoice()
        other._l10n_py_edi_send()
        self.assertFalse(other.l10n_py_edi_deferred)
        self.assertEqual(other.l10n_py_edi_status, "processing")

    def test_deferred_rejected_is_signed_again(self):
        move = self._create_invoice()
        self._defer(move)
        signed = move.l10n_py_edi_xml
        self.sifen.answer("recibe", _protocol("Rechazado", "1300", "Receptor"))
        self.sifen.answer("recibe", _approved())
        self.env["account.move"]._cron_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "rejected")
        self.assertFalse(move.l10n_py_edi_deferred)
        move.partner_id.name = "Nombre Corregido SA"
        move.action_retry_edi()
        self.assertEqual(move.l10n_py_edi_status, "accepted")
        self.assertNotEqual(move.l10n_py_edi_xml, signed)

    def test_deferred_back_to_draft(self):
        move = self._create_invoice()
        self._defer(move)
        move.button_draft()
        self.assertFalse(move.l10n_py_edi_deferred or move.l10n_py_edi_xml)
        self.assertFalse(move.l10n_py_kude_pdf)

    def test_log_keeps_the_messages(self):
        move = self._accepted_move()
        log = self.env["l10n_py.edi.log"].search(
            [("cdc", "=", move.l10n_py_cdc)], limit=1
        )
        self.assertIn("rEnviDe", log.request_data)
        self.assertIn("0260", log.response_data)
        self.assertNotIn(self.connector.l10n_py_csc, log.request_data)
