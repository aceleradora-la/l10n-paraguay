# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# Estados normalizados que puede devolver un conector (contrato de resultado).
RESULT_STATUSES = ("accepted", "accepted_obs", "processing", "rejected", "error")


class EdiTransportError(UserError):
    """Error de red de un conector.

    ``uncertain``: el pedido salió y no hubo respuesta, así que el proveedor
    pudo haberlo recibido. No se debe reenviar automáticamente ni pasar a
    contingencia sin verificar antes.
    """

    def __init__(self, message, code="", uncertain=False):
        super().__init__(message)
        self.code = code
        self.uncertain = uncertain


# Fallas de conexión en las que es seguro que el pedido no llegó a salir
_NEVER_SENT_MARKERS = (
    "NewConnectionError",
    "NameResolutionError",
    "ConnectTimeoutError",
    # el certificado no fue aceptado al negociar TLS
    "CERTIFICATE_VERIFY_FAILED",
    "HANDSHAKE_FAILURE",
)


class EDIConnector(models.Model):
    """Interfaz de transporte hacia SIFEN.

    Cada proveedor (directo, FacturaSend, ...) agrega su valor a ``provider_type``
    con ``selection_add`` e implementa los métodos públicos. Todos devuelven el
    **contrato de resultado normalizado** (ver ``_make_result``)::

        {
            "success": bool,
            "status": "accepted" | "accepted_obs" | "processing" | "rejected" | "error",
            "result": {
                "deList": [{"cdc", "qr", "xml", "pdf", "protocol", "approval_date",
                            "digest", "code", "message"}],
                "loteId": str | None,
            },
            "errors": [{"code": str, "message": str, "source": "sifen" | "provider"}],
            "retryable": bool,
            "raw": str | dict | None,
        }

    ``success``/``result``/``error`` se mantienen por compatibilidad con los
    conectores que solo devuelven ``{"success", "result", "error"}``;
    ``account.move._l10n_py_normalize_result`` los completa.
    """

    _name = "l10n_py.edi.connector"
    _description = "Conector EDI Paraguay"

    name = fields.Char(required=True)
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    provider_type = fields.Selection(
        selection=[],
        string="Proveedor",
        required=True,
    )
    environment = fields.Selection(
        [("test", "Pruebas"), ("prod", "Producción")],
        default="test",
        required=True,
    )
    active = fields.Boolean(default=True)
    timeout = fields.Integer(default=30)

    _company_unique = models.Constraint(
        "unique(company_id)",
        "Solo un conector EDI por empresa",
    )

    # === Capacidades ===

    def _get_capabilities(self):
        """Capacidades del proveedor. Los conectores sobreescriben y actualizan.

        Claves: ``batch`` (envío por lote), ``async`` (respuesta diferida que
        requiere ``check_status``), ``events`` (set de eventos soportados:
        ``cancel``, ``inutilization``, ``nomination``, ``receipt_*``),
        ``pdf`` (el proveedor genera el KuDE), ``ruc_query``, ``contingency``
        (emisión con iTipEmi=2), ``deferred`` (firma localmente con
        ``sign_document`` y transmite después el mismo XML), ``preview`` (puede
        generar XML/QR sin transmitir).
        """
        self.ensure_one()
        return {
            "batch": False,
            "async": False,
            "events": set(),
            "pdf": False,
            "ruc_query": False,
            "contingency": False,
            "deferred": False,
            "preview": False,
        }

    def supports(self, capability):
        """``True`` si el proveedor soporta la capacidad (o el evento) dado."""
        caps = self._get_capabilities()
        if capability in caps:
            return bool(caps[capability])
        return capability in caps.get("events", set())

    # === Helpers del contrato de resultado ===

    @staticmethod
    def _make_result(
        status, documents=None, batch_id=None, errors=None, raw=None, retryable=False
    ):
        """Construye un resultado normalizado.

        :param status: uno de ``RESULT_STATUSES``.
        :param documents: lista de dicts con ``cdc``, ``qr``, ``xml``, ``pdf``,
            ``protocol``, ``approval_date``, ``digest``, ``code``, ``message``.
        :param errors: lista de ``(code, message)``, ``(code, message, source)``
            o dicts ``{"code", "message", "source"}``.
        """
        if status not in RESULT_STATUSES:
            raise ValueError(f"Estado de resultado inválido: {status}")
        norm_errors = []
        for err in errors or []:
            if isinstance(err, dict):
                code = err.get("code")
                message = err.get("message")
                source = err.get("source") or "provider"
            else:
                code, message = err[0], err[1]
                source = err[2] if len(err) > 2 else "provider"
            norm_errors.append(
                {
                    "code": str(code or ""),
                    "message": str(message or ""),
                    "source": source,
                }
            )
        error_text = "; ".join(
            f"{e['code']}: {e['message']}" if e["code"] else e["message"]
            for e in norm_errors
        )
        return {
            "success": status in ("accepted", "accepted_obs", "processing"),
            "status": status,
            "result": {"deList": list(documents or []), "loteId": batch_id},
            "errors": norm_errors,
            "error": error_text or None,
            "retryable": retryable,
            "raw": raw,
        }

    def _error_result(
        self, message, code="", source="provider", retryable=True, raw=None
    ):
        """Resultado de error (transporte/proveedor), reintentable por defecto."""
        return self._make_result(
            "error", errors=[(code, message, source)], raw=raw, retryable=retryable
        )

    def _l10n_py_transport_result(self, error, code, idempotent=False, pending=None):
        """Resultado normalizado de un error de red (``EdiTransportError``).

        * No se llegó a conectar: ``error`` reintentable.
        * Incierto (sin respuesta después de enviar): con ``pending`` (dict
          del documento, con su CDC) queda ``processing`` y lo resuelve la
          consulta de estado; si la operación es ``idempotent`` se reintenta;
          si no, ``error`` **no** reintentable y marcado ``uncertain`` para
          que nadie lo reenvíe sin verificar en el proveedor.
        * Cualquier otro ``UserError`` (configuración): no reintentable.
        """
        uncertain = bool(getattr(error, "uncertain", False))
        errors = [(code, str(error), "provider")]
        if uncertain and pending:
            result = self._make_result("processing", documents=[pending], errors=errors)
        else:
            transport = isinstance(error, EdiTransportError)
            result = self._make_result(
                "error",
                errors=errors,
                retryable=transport and (idempotent or not uncertain),
            )
        if uncertain:
            result["uncertain"] = True
        return result

    def _l10n_py_http_result(self, status_code, errors, raw=None):
        """Resultado de una respuesta HTTP sin documento procesado.

        * 401/403: credenciales → ``error`` no reintentable (no es un rechazo
          del documento).
        * 408/425/429/5xx: el proveedor no pudo atender → ``error`` reintentable.
        * otros 4xx: el proveedor rechazó el pedido → ``rejected``.
        * 2xx/3xx con un cuerpo inesperado: ``error`` incierto (pudo procesarse).
        """
        status_code = int(status_code or 0)
        if status_code in (401, 403):
            return self._make_result("error", errors=errors, raw=raw, retryable=False)
        if status_code >= 500 or status_code in (408, 425, 429):
            return self._make_result("error", errors=errors, raw=raw, retryable=True)
        if status_code >= 400:
            return self._make_result("rejected", errors=errors, raw=raw)
        result = self._make_result("error", errors=errors, raw=raw, retryable=False)
        result["uncertain"] = True
        return result

    # === Interfaz pública (cada proveedor implementa) ===

    def send_document(self, invoice_data):
        """Envía un DE. Devuelve el resultado normalizado."""
        self.ensure_one()
        raise UserError(
            _("El proveedor '%s' no implementa el envío de documentos")
            % self.provider_type
        )

    def send_documents(self, documents_data):
        """Envía varios DE. Devuelve una lista de resultados, uno por documento
        y en el mismo orden. Por defecto itera ``send_document``; los
        proveedores con lote sobreescriben."""
        self.ensure_one()
        return [self.send_document(data) for data in documents_data]

    def sign_document(self, invoice_data):
        """Firma un DE **sin transmitirlo**: ``{"cdc", "xml", "qr"}``. Solo para
        proveedores ``deferred``: al transmitirlo reciben ese mismo XML en
        ``invoice_data["xmlFirmado"]``."""
        self.ensure_one()
        raise UserError(
            _("El proveedor '%s' no firma documentos localmente") % self.provider_type
        )

    def check_status(self, document_ref):
        """Consulta el estado de un DE o lote ya enviado (``document_ref`` es
        el CDC o el id de lote, según lo que haya devuelto el envío).
        Devuelve el resultado normalizado."""
        self.ensure_one()
        raise UserError(
            _("El proveedor '%s' no implementa la consulta de estado")
            % self.provider_type
        )

    def cancel_document(self, document_id, reason=""):
        """Evento de cancelación de un DE aprobado. Resultado normalizado
        (``status`` ``accepted`` = cancelado, ``processing`` = en proceso)."""
        self.ensure_one()
        raise UserError(
            _("El proveedor '%s' no implementa la cancelación") % self.provider_type
        )

    def send_event(self, event_type, payload):
        """Envía un evento genérico (``nomination``, ``receipt_conformity``...).
        Resultado normalizado."""
        self.ensure_one()
        raise UserError(
            _("El proveedor '%(provider)s' no implementa el evento '%(event)s'")
            % {"provider": self.provider_type, "event": event_type}
        )

    def inutilize_range(self, data):
        """Inutiliza un rango de numeración. Resultado normalizado."""
        self.ensure_one()
        raise UserError(
            _("El proveedor '%s' no implementa la inutilización") % self.provider_type
        )

    def get_document_pdf(self, cdc):
        """KuDE en PDF generado por el proveedor (bytes) o ``None`` si no lo
        genera: en ese caso lo produce el reporte QWeb de este módulo."""
        self.ensure_one()

    def query_ruc(self, ruc):
        """Consulta de RUC en SIFEN. Devuelve dict con ``ruc``, ``name``,
        ``status`` o levanta UserError si no está soportado."""
        self.ensure_one()
        raise UserError(
            _("El proveedor '%s' no implementa la consulta de RUC") % self.provider_type
        )

    def preview_document(self, invoice_data):
        """XML sin firmar ni enviar, o ``None`` si el proveedor no puede
        generarlo localmente (proveedores REST)."""
        self.ensure_one()

    def preview_qr(self, invoice_data):
        """``{"cdc", "qr"}`` sin transmitir, o ``None`` si no está soportado."""
        self.ensure_one()

    def test_connection(self):
        """Prueba de conectividad. Devuelve una acción de notificación."""
        self.ensure_one()
        raise UserError(
            _("El proveedor '%s' no implementa la prueba de conexión")
            % self.provider_type
        )

    # === Helper HTTP para proveedores REST ===

    def _l10n_py_rest_request(
        self,
        method,
        url,
        operation_type,
        error_prefix,
        *,
        json=None,
        data=None,
        files=None,
        headers=None,
        params=None,
        expect_json=True,
        cdc=None,
        timeout=None,
        cert=None,
    ):
        """Llamada HTTP con registro en ``l10n_py.edi.log``.

        Devuelve ``(status_code, body)``: ``body`` es el JSON decodificado
        (``dict``/``list``) o los bytes crudos si ``expect_json`` es falso o
        la respuesta no es JSON. Los errores de red se levantan como
        ``EdiTransportError`` (un ``UserError``) con código
        ``<error_prefix>-CONN`` (no se llegó a conectar) o ``-TIMEOUT`` (sin
        respuesta: ``uncertain``); el conector los convierte con
        ``_l10n_py_transport_result``. ``cert`` es el certificado de cliente
        ``(certificado, clave)`` para mTLS.
        """
        import json as json_lib
        import time

        import requests  # import perezoso: dependencia de los conectores REST

        self.ensure_one()
        started = time.monotonic()
        request_data = json if json is not None else data
        replayed = self._l10n_py_replay_fixture(operation_type)
        if replayed is not None:
            status_code, body = replayed["status_code"], replayed["body"]
            self._l10n_py_rest_log(
                operation_type,
                url,
                method,
                request_data,
                body,
                status_code < 400,
                None if status_code < 400 else "replay",
                started,
                status_code=status_code,
                cdc=cdc,
            )
            return status_code, body
        try:
            response = requests.request(
                method,
                url,
                json=json,
                data=data,
                files=files,
                params=params or None,
                headers=headers or None,
                timeout=timeout or self.timeout or 30,
                cert=cert,
            )
        except requests.exceptions.RequestException as e:
            error = self._l10n_py_transport_error(e, error_prefix)
            self._l10n_py_rest_log(
                operation_type,
                url,
                method,
                request_data,
                None,
                False,
                str(error),
                started,
                cdc=cdc,
            )
            raise error from e
        body = response.content
        if expect_json:
            try:
                body = response.json()
            except ValueError:
                body = {
                    "_raw": response.text[:1000],
                    "_error": _("Respuesta no JSON (HTTP %s)") % response.status_code,
                }
        ok = response.status_code < 400
        error = None
        if not ok:
            error = (
                json_lib.dumps(body, ensure_ascii=False)[:500]
                if isinstance(body, dict | list)
                else response.text[:500]
            )
        self._l10n_py_rest_log(
            operation_type,
            url,
            method,
            request_data,
            body
            if expect_json or response.content.lstrip().startswith(b"<")
            else f"<{len(response.content)} bytes>",
            ok,
            error,
            started,
            status_code=response.status_code,
            cdc=cdc,
        )
        self._l10n_py_record_fixture(
            operation_type,
            {
                "method": method,
                "url": url,
                "headers": headers,
                "json": json,
                "data": data,
                "params": params,
            },
            response.status_code,
            body,
        )
        return response.status_code, body

    @api.model
    def _l10n_py_transport_error(self, exc, error_prefix):
        """``EdiTransportError`` a partir de una excepción de ``requests``."""
        import requests

        if isinstance(exc, requests.exceptions.ConnectTimeout):
            return EdiTransportError(
                _("%s-CONN: no se pudo conectar con el proveedor (tiempo agotado)")
                % error_prefix,
                code=f"{error_prefix}-CONN",
            )
        if isinstance(exc, requests.exceptions.Timeout):
            return EdiTransportError(
                _(
                    "%s-TIMEOUT: el proveedor no respondió a tiempo; "
                    "el pedido pudo haber llegado"
                )
                % error_prefix,
                code=f"{error_prefix}-TIMEOUT",
                uncertain=True,
            )
        detail = repr(exc)
        never_sent = any(marker in detail for marker in _NEVER_SENT_MARKERS)
        return EdiTransportError(
            _("%(prefix)s-CONN: no se pudo conectar con el proveedor: %(err)s")
            % {"prefix": error_prefix, "err": exc},
            code=f"{error_prefix}-CONN",
            uncertain=not never_sent,
        )

    # === Grabación y reproducción de respuestas (homologación) ===

    _L10N_PY_SECRET_KEYS = (
        "authorization",
        "api_key",
        "apikey",
        "token",
        "password",
        "recordid",
        "csc",
        "secret",
        "x-api-key",
        "access_token",
        "refresh_token",
        "client_secret",
        "cookie",
        "set-cookie",
        "company_id",
        "tenant",
    )

    @api.model
    def _l10n_py_fixture_dirs(self):
        """``(record_dir, replay_dir)`` de ``ir.config_parameter``
        ``l10n_py.edi.record_dir`` / ``l10n_py.edi.replay_dir``."""
        icp = self.env["ir.config_parameter"].sudo()
        return (
            icp.get_param("l10n_py.edi.record_dir") or None,
            icp.get_param("l10n_py.edi.replay_dir") or None,
        )

    @classmethod
    def _l10n_py_redact(cls, value):
        """Copia de ``value`` con credenciales reemplazadas por ``***``."""
        if isinstance(value, dict):
            return {
                k: (
                    "***"
                    if str(k).lower() in cls._L10N_PY_SECRET_KEYS
                    else cls._l10n_py_redact(v)
                )
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [cls._l10n_py_redact(v) for v in value]
        if isinstance(value, bytes):
            try:
                return value.decode("utf-8")
            except UnicodeDecodeError:
                return f"<{len(value)} bytes>"
        return value

    def _l10n_py_fixture_path(self, base_dir, operation_type):
        import os

        return os.path.join(base_dir, self.provider_type or "local", operation_type)

    def _l10n_py_record_fixture(self, operation_type, request, status_code, body):
        """Guarda request/response (redactados) como JSON numerado en
        ``<record_dir>/<proveedor>/<operación>/``. Solo si el parámetro
        ``l10n_py.edi.record_dir`` está definido."""
        import json as json_lib
        import os
        import time as time_lib

        record_dir, _replay = self._l10n_py_fixture_dirs()
        if not record_dir:
            return None
        folder = self._l10n_py_fixture_path(record_dir, operation_type)
        os.makedirs(folder, exist_ok=True)
        seq = len([f for f in os.listdir(folder) if f.endswith(".json")]) + 1
        path = os.path.join(folder, f"{seq:04d}-{int(time_lib.time())}.json")
        payload = {
            "provider": self.provider_type,
            "operation": operation_type,
            "request": self._l10n_py_redact(request),
            "status_code": status_code,
            "body": self._l10n_py_redact(body),
        }
        with open(path, "w", encoding="utf-8") as fh:
            json_lib.dump(payload, fh, ensure_ascii=False, indent=2, default=str)
        return path

    def _l10n_py_replay_fixture(self, operation_type):
        """Siguiente fixture no consumido de
        ``<replay_dir>/<proveedor>/<operación>/`` (orden alfabético), o
        ``None`` si no hay reproducción configurada. Levanta ``UserError`` si
        el directorio existe pero se agotaron los fixtures."""
        import json as json_lib
        import os

        _record, replay_dir = self._l10n_py_fixture_dirs()
        if not replay_dir:
            return None
        folder = self._l10n_py_fixture_path(replay_dir, operation_type)
        if not os.path.isdir(folder):
            raise UserError(
                _("Reproducción de fixtures: no hay grabaciones en %s") % folder
            )
        cursors = self.env.registry.__dict__.setdefault("_l10n_py_replay_cursor", {})
        files = sorted(f for f in os.listdir(folder) if f.endswith(".json"))
        index = cursors.get(folder, 0)
        if index >= len(files):
            raise UserError(
                _("Reproducción de fixtures: se agotaron las grabaciones de %s")
                % folder
            )
        cursors[folder] = index + 1
        with open(os.path.join(folder, files[index]), encoding="utf-8") as fh:
            fixture = json_lib.load(fh)
        body = fixture.get("body")
        if isinstance(body, str) and body.lstrip().startswith("<"):
            body = body.encode("utf-8")
        return {"status_code": int(fixture.get("status_code") or 200), "body": body}

    @api.model
    def _l10n_py_reset_replay(self):
        self.env.registry.__dict__.pop("_l10n_py_replay_cursor", None)

    def _l10n_py_rest_log(
        self,
        operation_type,
        url,
        method,
        request,
        response,
        ok,
        error,
        started,
        status_code=0,
        cdc=None,
    ):
        import json as json_lib
        import time

        # El log lo leen usuarios EDI que no ven las credenciales del
        # conector: se guarda siempre redactado.
        safe_request = request
        if isinstance(request, dict | list):
            safe_request = self._l10n_py_redact(
                json_lib.loads(json_lib.dumps(request, default=str))
            )
        elif isinstance(request, bytes):
            safe_request = self._l10n_py_redact(request)
        if isinstance(response, bytes):
            response = self._l10n_py_redact(response)
        self.env["l10n_py.edi.log"].sudo().log_operation(
            operation_type=operation_type,
            provider=self.provider_type or "local",
            company_id=self.company_id.id,
            request_data=safe_request,
            response_data=response,
            execution_time=(time.monotonic() - started) * 1000,
            success=ok,
            error_message=error,
            endpoint=url,
            method=method,
            status_code=status_code,
            cdc=cdc,
        )

    def _notify(self, title, message, notif_type="success"):
        """Acción de notificación para ``test_connection`` y similares."""
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": title,
                "message": message,
                "type": notif_type,
                "sticky": notif_type != "success",
            },
        }
