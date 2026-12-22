# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Mensajes de los servicios web de SIFEN (MT v150, capítulos 7 y 9).

Funciones puras: arman los pedidos SOAP 1.2 y leen las respuestas. El envío
(mTLS, tiempo de espera, log) lo hace el conector.
"""

import base64
import io
import re
import time
import zipfile

from lxml import etree
from signxml import CanonicalizationMethod, SignatureReference, XMLSigner, methods

NS = "http://ekuatia.set.gov.py/sifen/xsd"
SOAP_NS = "http://www.w3.org/2003/05/soap-envelope"

_HOSTS = {
    "test": "https://sifen-test.set.gov.py",
    "prod": "https://sifen.set.gov.py",
}
# pysifen 0.2.0 tiene mal las rutas de eventos y de consulta de RUC
_PATHS = {
    "recibe": "/de/ws/sync/recibe.wsdl",
    "recibe_lote": "/de/ws/async/recibe-lote.wsdl",
    "evento": "/de/ws/eventos/evento.wsdl",
    "consulta": "/de/ws/consultas/consulta.wsdl",
    "consulta_lote": "/de/ws/consultas/consulta-lote.wsdl",
    "consulta_ruc": "/de/ws/consultas/consulta-ruc.wsdl",
}

# Límites de un lote: MT v150 §9.2 (50 DE de un mismo tipo) y tamaño máximo
LOT_MAX_DOCUMENTS = 50
LOT_MAX_BYTES = 1000 * 1000

_XML_DECLARATION = re.compile(r"^\s*<\?xml[^>]*\?>\s*")


def endpoint(environment, service):
    host = _HOSTS["prod" if environment == "prod" else "test"]
    return host + _PATHS[service]


def message_id():
    """Identificador del mensaje (dId): numérico, hasta 15 dígitos."""
    return int(time.time() * 1000)


def strip_declaration(xml):
    return _XML_DECLARATION.sub("", xml)


def envelope(root, content):
    """Sobre SOAP con ``<root><dId/>content</root>`` en el namespace de SIFEN."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<env:Envelope xmlns:env="{SOAP_NS}"><env:Header/><env:Body>'
        f'<{root} xmlns="{NS}"><dId>{message_id()}</dId>{content}</{root}>'
        "</env:Body></env:Envelope>"
    ).encode()


def sign(root, key_pem, cert_pem):
    """Firma (RSA-SHA256) el primer hijo con ``Id`` de ``root`` y devuelve el XML.

    Con C14N exclusiva, como el ejemplo del MT v150 §7.6: la firma sigue siendo
    válida dentro del sobre SOAP, que declara sus propios namespaces.
    """
    exclusive = CanonicalizationMethod.EXCLUSIVE_XML_CANONICALIZATION_1_0
    signer = XMLSigner(
        method=methods.enveloped,
        signature_algorithm="rsa-sha256",
        digest_algorithm="sha256",
        c14n_algorithm=exclusive,
    )
    # SIFEN no admite prefijos: la firma declara su namespace por defecto
    signer.namespaces = {None: "http://www.w3.org/2000/09/xmldsig#"}
    signed_id = next(child.get("Id") for child in root if child.get("Id"))
    signed = signer.sign(
        root,
        key=key_pem,
        cert=cert_pem,
        reference_uri=[SignatureReference(URI=f"#{signed_id}", c14n_method=exclusive)],
    )
    return etree.tostring(signed, encoding="unicode")


def zip_lot(signed_xmls):
    """Campo xDE de un lote: ZIP en base64 con ``<rLoteDE>`` y los rDE firmados.

    Cada rDE conserva su propia declaración de namespace (MT v150 §7.2.2.2).
    """
    content = "".join(strip_declaration(xml) for xml in signed_xmls)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "lote.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><rLoteDE>{content}</rLoteDE>',
        )
    return base64.b64encode(buffer.getvalue()).decode()


def split_lots(items, get_xml):
    """Divide ``items`` en lotes ``(items, xDE)`` que respetan los límites."""
    lots = []
    pending = [
        items[i : i + LOT_MAX_DOCUMENTS]
        for i in range(0, len(items), LOT_MAX_DOCUMENTS)
    ]
    while pending:
        chunk = pending.pop(0)
        zipped = zip_lot([get_xml(item) for item in chunk])
        if len(zipped) > LOT_MAX_BYTES and len(chunk) > 1:
            half = len(chunk) // 2
            pending[:0] = [chunk[:half], chunk[half:]]
            continue
        lots.append((chunk, zipped))
    return lots


def parse(body):
    """Raíz XML de la respuesta, o ``None`` si el cuerpo no es XML.

    SIFEN contesta los errores de validación con HTTP 400 y a veces
    ``text/html``, pero el cuerpo es un SOAP válido.
    """
    if not isinstance(body, bytes) or not body.lstrip().startswith(b"<"):
        return None
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    try:
        return etree.fromstring(body.strip(), parser)
    except etree.XMLSyntaxError:
        return None


def nodes(root, name):
    return root.xpath(f".//*[local-name()='{name}']")


def text(root, name):
    """Texto del primer elemento ``name`` (sin importar el prefijo) o ''."""
    for node in nodes(root, name):
        return (node.text or "").strip()
    return ""


def messages(root):
    """Lista ``(código, mensaje)`` de los gResProc, o del mensaje suelto."""
    found = [(text(n, "dCodRes"), text(n, "dMsgRes")) for n in nodes(root, "gResProc")]
    if not found and (nodes(root, "dCodRes") or nodes(root, "dMsgRes")):
        found = [(text(root, "dCodRes"), text(root, "dMsgRes"))]
    return found


def status(value):
    """Estado del contrato EDI a partir de dEstRes."""
    value = (value or "").strip().lower()
    if value == "aprobado":
        return "accepted"
    if value.startswith("aprobado"):  # "Aprobado con observación"
        return "accepted_obs"
    return "rejected"


def document_container(root):
    """``(protocolo, cancelado)`` del DE devuelto por la consulta por CDC.

    ``xContenDE`` trae el DE, su protocolo y los eventos registrados; puede
    venir como XML o como texto escapado.
    """
    containers = nodes(root, "xContenDE")
    if not containers:
        return "", False
    container = containers[0]
    content = (container.text or "") + "".join(
        etree.tostring(child, encoding="unicode") for child in container
    )
    protocol = re.search(r"<(?:[\w.-]+:)?dProtAut>\s*(\d+)", content)
    cancelled = re.search(r"<(?:[\w.-]+:)?rGeVeCan[\s/>]", content)
    return protocol.group(1) if protocol else "", bool(cancelled)
