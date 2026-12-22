# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Eventos de SIFEN (MT v150, capítulo 11; nominación: NT 14, 19, 25 y 27).

Convierte el payload canónico de ``l10n_py.edi.event`` en el XML firmado del
evento. El orden de los campos es el de ``Evento_v150.xsd``.
"""

import re
from datetime import datetime, timedelta, timezone

from lxml import etree

from odoo.exceptions import UserError

from .rde_builder import (
    _TIP_DOC_REC_DESC,
    RDeBuilder,
    _catalog_text,
    _dec,
    _doc_id,
    _house_number,
    _phone,
)
from .sifen_ws import NS

_XSI = "http://www.w3.org/2001/XMLSchema-instance"
# Hora oficial de Paraguay: UTC-3 todo el año desde octubre de 2024
PY_TZ = timezone(timedelta(hours=-3))
_EMAIL = re.compile(
    r"[0-9a-zA-Z][0-9a-zA-Z.\-_]*@([0-9a-zA-Z][0-9a-zA-Z\-_]*\.)+[a-zA-Z]{2,9}"
)
# iTipIDRec admitidos en la nominación (5 = innominado no aplica)
_NOMINATION_DOC_TYPES = (1, 2, 3, 4, 6, 9)


def _cancel(env, data):
    return "rGeVeCan", [("Id", data["cdc"]), ("mOtEve", _reason(env, data))]


def _inutilization(env, data):
    return "rGeVeInu", [
        ("dNumTim", data.get("timbrado")),
        ("dEst", data.get("establecimiento") or "001"),
        ("dPunExp", data.get("punto") or "001"),
        ("dNumIn", data.get("numeroDesde")),
        ("dNumFin", data.get("numeroHasta")),
        ("iTiDE", int(data.get("tipoDocumento") or 1)),
        ("mOtEve", _reason(env, data)),
    ]


def _receiver(env, data, doc_types):
    """Identificación del receptor en los eventos de notificación y
    desconocimiento: RUC si es contribuyente, documento si no lo es."""
    values = [
        ("iTipRec", int(data.get("tipoReceptor") or 1)),
        ("dNomRec", _name(env, data.get("nombre"))),
    ]
    if values[0][1] == 1:
        if not data.get("ruc") or data.get("dv") in (None, ""):
            raise UserError(env._("El receptor contribuyente necesita RUC y DV."))
        return values + [("dRucRec", data["ruc"]), ("dDVRec", data["dv"])]
    doc_type = int(data.get("documentoTipo") or 0)
    number = _doc_id(data.get("documentoNumero"))
    if doc_type not in doc_types or not number:
        raise UserError(
            env._("El receptor no contribuyente necesita tipo y número de documento.")
        )
    return values + [("dTipIDRec", doc_type), ("dNumID", number)]


def _receipt_notification(env, data):
    return "rGeVeNotRec", [
        ("Id", data["cdc"]),
        ("dFecEmi", data.get("fechaEmision")),
        ("dFecRecep", data.get("fechaRecepcion")),
        *_receiver(env, data, (1, 2, 3, 4)),
        ("dTotalGs", _dec(data.get("totalPYG"))),
    ]


def _receipt_conformity(env, data):
    conformity = int(data.get("tipoConformidad") or 1)
    return "rGeVeConf", [
        ("Id", data["cdc"]),
        ("iTipConf", conformity),
        # fecha estimada de recepción: solo en la conformidad parcial
        ("dFecRecep", data.get("fechaRecepcion") if conformity == 2 else None),
    ]


def _receipt_disconformity(env, data):
    return "rGeVeDisconf", [("Id", data["cdc"]), ("mOtEve", _reason(env, data))]


def _receipt_unknown(env, data):
    return "rGeVeDescon", [
        ("Id", data["cdc"]),
        ("dFecEmi", data.get("fechaEmision")),
        ("dFecRecep", data.get("fechaRecepcion")),
        *_receiver(env, data, (1, 2, 3, 4)),
        ("mOtEve", _reason(env, data)),
    ]


def _nomination(env, data):
    nature = int(data.get("naturalezaReceptor") or 1)
    operation = int(data.get("tipoOperacion") or 1)
    if nature == 1 and operation != 1:
        raise UserError(
            env._(
                "Un receptor del exterior se nomina como no contribuyente: "
                "corrija el tipo de contribuyente del contacto."
            )
        )
    values = [
        ("Id", data["cdc"]),
        ("mOtEve", _reason(env, data)),
        ("iNatRec", nature),
        ("iTiOpe", operation),
        ("cPaisRec", data.get("pais") or "PRY"),
        ("dDesPaisRe", data.get("paisDescripcion") or "Paraguay"),
    ]
    if nature == 1:
        if not data.get("ruc") or data.get("dvReceptor") in (None, ""):
            raise UserError(env._("El receptor contribuyente necesita RUC y DV."))
        values += [
            ("iTiContRec", int(data.get("tipoContribuyente") or 1)),
            ("dRucRec", data["ruc"]),
            ("dDVRec", data["dvReceptor"]),
        ]
    else:
        doc_type = int(data.get("documentoTipo") or 0)
        number = _doc_id(data.get("documentoNumero"))
        if doc_type not in _NOMINATION_DOC_TYPES or not number:
            raise UserError(
                env._(
                    "El receptor no contribuyente necesita tipo y número de "
                    "documento (no puede ser innominado)."
                )
            )
        values += [
            ("iTipIDRec", doc_type),
            # 9 = otro: descripción libre de 9 a 41 caracteres
            (
                "dDTipIDRec",
                _TIP_DOC_REC_DESC[doc_type].value
                if doc_type in _TIP_DOC_REC_DESC
                else "Otro documento",
            ),
            ("dNumIDRec", number),
        ]
    values.append(("dNomRec", _name(env, data.get("razonSocial"))))
    trade_name = (data.get("nombreFantasia") or "").strip()
    if len(trade_name) >= 4:
        values.append(("dNomFanRec", trade_name[:255]))
    values += _nomination_address(env, data, foreign=operation == 4)
    values.append(("dTelRec", _phone(data.get("telefono"))))
    email = (data.get("email") or "").strip()
    if _EMAIL.fullmatch(email):
        values.append(("dEmailRec", email))
    code = str(data.get("codigo") or "")
    if code:
        values.append(("dCodCliente", code.zfill(3)[:15]))
    return "rGEveNom", values


def _nomination_address(env, data, foreign):
    street = (data.get("direccion") or "").strip()
    if street in ("", "N/A"):
        if foreign:
            raise UserError(
                env._(
                    "La dirección es obligatoria para nominar a un receptor exterior."
                )
            )
        return []
    values = [
        ("dDirRec", street[:255]),
        ("dNumCasRec", _house_number(data.get("numeroCasa"))),
    ]
    # Departamento y ciudad son del catálogo de Paraguay y van juntos
    if not foreign and data.get("departamento") and data.get("ciudad"):
        code, description = RDeBuilder._department(data["departamento"])
        city = _catalog_text(data.get("ciudadDescripcion"))
        if code and city:
            values += [
                ("cDepRec", code.value),
                ("dDesDepRec", description.value),
                ("cCiuRec", int(data["ciudad"])),
                ("dDesCiuRec", city[:30]),
            ]
    return values


def _reason(env, data):
    reason = (data.get("motivo") or "").strip()
    if not 5 <= len(reason) <= 500:
        raise UserError(env._("El motivo debe tener entre 5 y 500 caracteres."))
    return reason


def _name(env, value):
    name = (value or "").strip()
    if len(name) < 4:
        raise UserError(
            env._(
                "El nombre o razón social del receptor debe tener 4 caracteres o más."
            )
        )
    return name[:255]


_BUILDERS = {
    "cancel": _cancel,
    "inutilization": _inutilization,
    "nomination": _nomination,
    "receipt_notification": _receipt_notification,
    "receipt_conformity": _receipt_conformity,
    "receipt_disconformity": _receipt_disconformity,
    "receipt_unknown": _receipt_unknown,
}
EVENT_TYPES = frozenset(_BUILDERS)


def build_event(env, event_type, data, event_id, signed_at=None):
    """``rGesEve`` sin firmar (elemento lxml, en el namespace de SIFEN)."""
    signed_at = signed_at or datetime.now(PY_TZ)
    group, values = _BUILDERS[event_type](env, data)
    root = etree.Element(f"{{{NS}}}rGesEve", nsmap={None: NS})
    event = etree.SubElement(root, f"{{{NS}}}rEve", Id=str(event_id))
    _add(event, "dFecFirma", signed_at.strftime("%Y-%m-%dT%H:%M:%S"))
    _add(event, "dVerFor", 150)
    container = _add(event, "gGroupTiEvt")
    node = _add(container, group)
    for tag, value in values:
        if value not in (None, ""):
            _add(node, tag, value)
    return root


def _add(parent, tag, value=None):
    node = etree.SubElement(parent, f"{{{NS}}}{tag}")
    if value is not None:
        node.text = str(value)
    return node


def event_message(signed_events):
    """Contenido de ``rEnviEventoDe`` (después de dId)."""
    return (
        f'<dEvReg><gGroupGesEve xmlns="{NS}" xmlns:xsi="{_XSI}" '
        f'xsi:schemaLocation="{NS} siRecepEvento_v150.xsd">'
        f"{''.join(signed_events)}</gGroupGesEve></dEvReg>"
    )
