# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

"""
RDeBuilder: Converts invoice_data dict → RDe binding object (SIFEN v150).

Usa los bindings v150 de la librería pysifen (pysifen.de.bindings.de_v150),
generados desde el XSD oficial del SET, con nombres de campo en originalCase
(dSisFact, gValorRestaItem, dBasExe).
"""

import logging
import re
import unicodedata
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from pysifen.de.bindings.de_v150.de_types_v150 import (
    TcCondNeg,
    TdCondTiCam,
    TdDcondCred,
    TdDcondOpe,
    TdDesAfecIva,
    TdDesIndPresValue,
    TdDesModTrans,
    TdDesMotEmi,
    TdDesNatVen,
    TdDesRespEmiNr,
    TdDesTiDe,
    TdDesTimp,
    TdDesTiPagValue,
    TdDesTipCons,
    TdDesTipDocAso,
    TdDesTipEmi,
    TdDesTipoDoc,
    TdDesTiTran,
    TdDesTtrans,
    TdDmotivTrasValue,
    TdDtipDoc,
    TdDtipDocRecValue,
    TdTipCons,
    TiModTrans,
    TiMotivTras,
    TiRespEmiNr,
    TiRespFlete,
    TiTimp,
    TiTiPago,
    TiTipoDoc,
    TiTtrans,
)
from pysifen.de.bindings.de_v150.de_v150 import RDe as RDeBinding
from pysifen.de.bindings.de_v150.de_v150 import (
    TDe,
    TgActEco,
    TgCamAe,
    TgCamCond,
    TgCamDeasoc,
    TgCamEnt,
    TgCamFe,
    TgCamFuFd,
    TgCamItem,
    TgCamIva,
    TgCamNcde,
    TgCamNre,
    TgCamSal,
    TgCamTrans,
    TgCopeDe,
    TgCuotas,
    TgDaGoc,
    TgDatRec,
    TgDtim,
    TgDtipDe,
    TgEmis,
    TgOpeCom,
    TgPagCont,
    TgPagCred,
    TgPagCredICondCred,
    TgRasMerc,
    TgTotSub,
    TgTransp,
    TgValorItem,
    TgValorRestaItem,
    TgVehTras,
)
from pysifen.de.bindings.de_v150.departamentos_v141 import (
    TDepartamentos,
    TDesDepartamento,
)
from pysifen.de.bindings.de_v150.monedas_v150 import CMondT
from pysifen.de.bindings.de_v150.unidades_medida_v141 import TcUniMed, TdDesUniMed
from pysifen.de.bindings.de_v150.xmldsig_core_schema import (
    CanonicalizationMethod,
    Signature,
    SignatureMethod,
    SignatureValue,
    SignedInfo,
)
from xsdata.models.datatype import XmlDate

_logger = logging.getLogger(__name__)

# === Lookup tables for SIFEN description enums ===

_TIP_EMI_DESC = {1: TdDesTipEmi.NORMAL, 2: TdDesTipEmi.CONTINGENCIA}

_TI_DE_DESC = {
    1: TdDesTiDe.FACTURA_ELECTR_NICA,
    4: TdDesTiDe.AUTOFACTURA_ELECTR_NICA,
    5: TdDesTiDe.NOTA_DE_CR_DITO_ELECTR_NICA,
    6: TdDesTiDe.NOTA_DE_D_BITO_ELECTR_NICA,
    7: TdDesTiDe.NOTA_DE_REMISI_N_ELECTR_NICA,
}

_IND_PRES_DESC = {
    1: TdDesIndPresValue.OPERACI_N_PRESENCIAL,
    2: TdDesIndPresValue.OPERACI_N_ELECTR_NICA,
    3: TdDesIndPresValue.OPERACI_N_TELEMARKETING,
    4: TdDesIndPresValue.VENTA_A_DOMICILIO,
    5: TdDesIndPresValue.OPERACI_N_BANCARIA,
}

_COND_OPE_DESC = {1: TdDcondOpe.CONTADO, 2: TdDcondOpe.CR_DITO}

_MOT_EMI_DESC = {
    1: TdDesMotEmi.DEVOLUCI_N_Y_AJUSTE_DE_PRECIOS,
    2: TdDesMotEmi.DEVOLUCI_N,
    3: TdDesMotEmi.DESCUENTO,
    4: TdDesMotEmi.BONIFICACI_N,
    5: TdDesMotEmi.CR_DITO_INCOBRABLE,
    6: TdDesMotEmi.RECUPERO_DE_COSTO,
    7: TdDesMotEmi.RECUPERO_DE_GASTO,
    8: TdDesMotEmi.AJUSTE_DE_PRECIO,
}

_AFEC_IVA_DESC = {
    1: TdDesAfecIva.GRAVADO_IVA,
    2: TdDesAfecIva.EXONERADO_ART_100_LEY_6380_2019,
    3: TdDesAfecIva.EXENTO,
    4: TdDesAfecIva.GRAVADO_PARCIAL_GRAV_EXENTO,
}

_TIP_DOC_ASO_DESC = {
    1: TdDesTipDocAso.ELECTR_NICO,
    2: TdDesTipDocAso.IMPRESO,
    3: TdDesTipDocAso.CONSTANCIA_ELECTR_NICA,
}

# Catálogos cuyo código es la posición (desde 1) de la descripción en el XSD
_TIP_TRA_DESC = dict(enumerate(TdDesTiTran, start=1))
_MOT_NRE_DESC = dict(enumerate(TdDmotivTrasValue, start=1))
_RESP_NRE_DESC = dict(enumerate(TdDesRespEmiNr, start=1))
_NAT_VEN_DESC = dict(enumerate(TdDesNatVen, start=1))
_TIP_DOC_ID_DESC = dict(enumerate(TdDtipDoc, start=1))
_TIP_DOC_REC_DESC = dict(enumerate(TdDtipDocRecValue, start=1))
_TIP_CONS_DESC = dict(enumerate(TdDesTipCons, start=1))
_TIPO_DOC_IMPRESO_DESC = dict(enumerate(TdDesTipoDoc, start=1))

# En el XSD los códigos y las descripciones están en el mismo orden
_UNI_MED_DESC = {
    code.value: desc for code, desc in zip(TcUniMed, TdDesUniMed, strict=True)
}
_DEP_DESC = {
    code.value: desc
    for code, desc in zip(TDepartamentos, TDesDepartamento, strict=True)
}

_CURRENCY_MAP = {m.value: m for m in CMondT}

_TIP_PAGO_DESC = dict(enumerate(TdDesTiPagValue, start=1))

_MOD_TRANS_DESC = {
    1: TdDesModTrans.TERRESTRE,
    2: TdDesModTrans.FLUVIAL,
    3: TdDesModTrans.A_REO,
    4: TdDesModTrans.MULTIMODAL,
}

_TIP_TRANS_DESC = {
    1: TdDesTtrans.PROPIO,
    2: TdDesTtrans.TERCERO,
}


class RDe(RDeBinding):
    """rDE con su namespace.

    El binding de sifen 0.2.0 no lo declara en la raíz: serializaba
    ``<rDE xmlns="">`` con los hijos prefijados, que el SET rechaza.
    """

    class Meta:
        name = "rDE"
        namespace = "http://ekuatia.set.gov.py/sifen/xsd"


def _get_currency_enum(currency_name):
    return _CURRENCY_MAP.get(currency_name, CMondT.PYG)


def _get_currency_desc(currency_name):
    _CURRENCY_DESC = {
        "PYG": "Guarani",
        "USD": "Dólar americano",
        "BRL": "Real",
        "EUR": "Euro",
        "ARS": "Peso argentino",
        "UYU": "Peso uruguayo",
    }
    return _CURRENCY_DESC.get(currency_name, currency_name)


def _dec(value, decimals=8):
    """Decimal con hasta ``decimals`` decimales y sin ceros a la derecha."""
    number = Decimal(str(value or 0)).quantize(
        Decimal(1).scaleb(-decimals), ROUND_HALF_UP
    )
    number = number.normalize()
    # normalize() pasa 100000 a 1E+5, que no es un xs:decimal válido
    return number.quantize(Decimal(1)) if number.as_tuple().exponent > 0 else number


def _catalog_text(text):
    """Mayúsculas sin acentos (conserva la Ñ), como en los catálogos del SET."""
    result = "".join(
        char
        if char == "Ñ"
        else "".join(
            c
            for c in unicodedata.normalize("NFKD", char)
            if not unicodedata.combining(c)
        )
        for char in unicodedata.normalize("NFC", str(text or "")).upper()
    )
    return result.strip() or None


def _doc_id(value):
    """Número de documento sin puntos ni espacios."""
    return re.sub(r"[.\s]", "", str(value or "")) or None


def _house_number(value):
    """Número de casa: SIFEN solo admite dígitos (0 = sin número)."""
    return int(re.sub(r"\D", "", str(value or "")) or 0)


def _phone(value):
    """Teléfono solo con dígitos, o None si no entra en los 6 a 15 de SIFEN."""
    digits = re.sub(r"\D", "", str(value or ""))
    return digits if 6 <= len(digits) <= 15 else None


class RDeBuilder:
    """Build SIFEN v150 RDe object from invoice_data dict."""

    def __init__(self, invoice_data, company_data, cdc):
        self.data = invoice_data
        self.company = company_data
        self.cdc = cdc
        self.doc_type = int(invoice_data.get("tipoDocumento", 1))
        self.currency = invoice_data.get("moneda") or "PYG"
        self.exchange_rate = _dec(invoice_data.get("tipoCambio"), 4)
        # D017: 1 = un tipo de cambio para todo el documento, 2 = por ítem
        self.exchange_condition = int(invoice_data.get("condicionTipoCambio") or 1)

    def build(self):
        """Build complete RDe (v150)."""
        tde = TDe(
            Id=self.cdc,
            dDVId=self.cdc[-1],
            dFecFirma=self.data.get("fechaFirma", self.data.get("fecha", "")),
            dSisFact=int(self.data.get("sistemaFacturacion", 1)),
            gOpeDE=self._build_gOpeDE(),
            gTimb=self._build_gTimb(),
            gDatGralOpe=self._build_gDatGralOpe(),
            gDtipDE=self._build_gDtipDE(),
        )
        # La nota de remisión no lleva totales
        if self.doc_type != 7:
            tde.gTotSub = self._build_gTotSub()

        transp_data = self.data.get("transporte")
        if transp_data:
            tde.gDtipDE.gTransp = self._build_gTransp(transp_data)

        assoc_docs = self.data.get("documentosAsociados", [])
        if assoc_docs:
            tde.gCamDEAsoc = self._build_gCamDEAsoc(assoc_docs)

        empty_signature = Signature(
            SignedInfo=SignedInfo(
                CanonicalizationMethod=CanonicalizationMethod(Algorithm=""),
                SignatureMethod=SignatureMethod(Algorithm=""),
            ),
            SignatureValue=SignatureValue(),
        )
        return RDe(
            dVerFor=150,
            DE=tde,
            Signature=empty_signature,
            gCamFuFD=TgCamFuFd(dCarQR=""),
        )

    def _build_gOpeDE(self):
        tip_emi = self.data.get("tipoEmision", 1)
        return TgCopeDe(
            iTipEmi=tip_emi,
            dDesTipEmi=_TIP_EMI_DESC.get(tip_emi, TdDesTipEmi.NORMAL),
            dCodSeg=self.data.get("codigoSeguridadAleatorio", "000000000"),
            dInfoEmi=self.data.get("informacionEmisor") or None,
            dInfoFisc=self.data.get("informacionFiscal") or None,
        )

    def _build_gTimb(self):
        ti_de = self.doc_type
        gtimb = TgDtim(
            iTiDE=ti_de,
            dDesTiDE=_TI_DE_DESC.get(ti_de, TdDesTiDe.FACTURA_ELECTR_NICA),
            dNumTim=self.data.get("timbrado", ""),
            dEst=self.data.get("establecimiento", "001"),
            dPunExp=self.data.get("punto", "001"),
            dNumDoc=self.data.get("numero", "0000001"),
            dFeIniT=self.data.get("timbradoFechaInicio", ""),
        )
        return gtimb

    def _build_gDatGralOpe(self):
        fecha_str = self.data.get("fecha", datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
        return TgDaGoc(
            dFeEmiDE=fecha_str,
            # La nota de remisión no informa la operación comercial
            gOpeCom=self._build_gOpeCom() if self.doc_type != 7 else None,
            gEmis=self._build_gEmis(),
            gDatRec=self._build_gDatRec(),
        )

    def _build_gOpeCom(self):
        ope_com = TgOpeCom(
            iTImp=TiTimp.VALUE_1,
            dDesTImp=TdDesTimp.IVA,
            cMoneOpe=_get_currency_enum(self.currency),
            dDesMoneOpe=_get_currency_desc(self.currency),
        )

        # D011/D012: solo factura y autofactura
        tip_tra = self.data.get("tipoTransaccion")
        if tip_tra and self.doc_type in (1, 4):
            ope_com.iTipTra = int(tip_tra)
            ope_com.dDesTipTra = _TIP_TRA_DESC[int(tip_tra)]

        if self.currency != "PYG":
            ope_com.dCondTiCam = TdCondTiCam(self.exchange_condition)
            if self.exchange_condition == 1 and self.exchange_rate:
                ope_com.dTiCam = self.exchange_rate

        return ope_com

    def _build_gEmis(self):
        department = self.company.get("departamento") or 1
        return TgEmis(
            dRucEm=self.company.get("ruc", ""),
            dDVEmi=self.company.get("dv", ""),
            iTipCont=self.company.get("tipoContribuyente", "2"),
            dNomEmi=self.company.get("razonSocial", ""),
            dNomFanEmi=self.company.get("nombreFantasia", ""),
            dDirEmi=self.company.get("direccion", ""),
            dNumCas=int(self.company.get("numeroCasa", 0)),
            cDepEmi=department,
            dDesDepEmi=self._department(department)[1],
            cDisEmi=(
                int(self.company["distrito"]) if self.company.get("distrito") else None
            ),
            cCiuEmi=int(self.company.get("ciudad", 1) or 1),
            dDesCiuEmi=_catalog_text(self.company.get("ciudadDescripcion")),
            dTelEmi=self.company.get("telefono", ""),
            dEmailE=self.company.get("email", ""),
            gActEco=[
                TgActEco(
                    cActEco=activity["codigo"],
                    dDesActEco=activity["descripcion"],
                )
                for activity in self.company.get("actividadesEconomicas", [])
            ],
        )

    def _build_gDatRec(self):
        cliente = self.data.get("cliente", {})
        rec = TgDatRec(
            iNatRec=cliente.get("naturalezaReceptor", "1"),
            iTiOpe=cliente.get("tipoOperacion", "1"),
            cPaisRec=cliente.get("pais", "PRY"),
            dDesPaisRe=cliente.get("paisDescripcion", "Paraguay"),
            dNomRec=cliente.get("razonSocial", ""),
            dNomFanRec=cliente.get("nombreFantasia", ""),
            dDirRec=cliente.get("direccion") or None,
        )
        # Con dirección, el número de casa es obligatorio (D218)
        if rec.dDirRec:
            rec.dNumCasRec = _house_number(cliente.get("numeroCasa"))
        if str(rec.iNatRec) == "1":
            if cliente.get("ruc"):
                rec.dRucRec = cliente["ruc"]
            if cliente.get("dvReceptor"):
                rec.dDVRec = cliente["dvReceptor"]
            if cliente.get("tipoContribuyente"):
                rec.iTiContRec = cliente["tipoContribuyente"]
        elif cliente.get("documentoTipo"):
            tipo_doc = int(cliente["documentoTipo"])
            rec.iTipIDRec = str(tipo_doc)
            rec.dDTipIDRec = _TIP_DOC_REC_DESC.get(tipo_doc, "Otro")
            if tipo_doc == 5:  # innominado
                rec.dNumIDRec = "0"
                rec.dNomRec = "Sin Nombre"
                rec.dNomFanRec = None
            else:
                rec.dNumIDRec = _doc_id(cliente.get("documentoNumero"))
        # Departamento y ciudad son del catálogo de Paraguay
        if str(rec.iTiOpe) != "4":
            if cliente.get("departamento"):
                rec.cDepRec, rec.dDesDepRec = self._department(cliente["departamento"])
            if cliente.get("ciudad"):
                rec.cCiuRec = int(cliente["ciudad"])
                rec.dDesCiuRec = _catalog_text(cliente.get("ciudadDescripcion"))
        if cliente.get("email"):
            rec.dEmailRec = cliente["email"]
        rec.dTelRec = _phone(cliente.get("telefono"))
        rec.dCelRec = _phone(cliente.get("celular"))
        return rec

    @staticmethod
    def _department(code):
        """``(código, descripción)`` de un departamento según el catálogo SIFEN."""
        code = int(code or 0)
        if code not in _DEP_DESC:
            return None, None
        return TDepartamentos(code), _DEP_DESC[code]

    def _build_gDtipDE(self):
        dtip = TgDtipDe()

        if self.doc_type == 1:
            factura = self.data.get("factura", {})
            presencia = factura.get("presencia", 1)
            dtip.gCamFE = TgCamFe(
                iIndPres=presencia,
                dDesIndPres=_IND_PRES_DESC.get(
                    presencia, TdDesIndPresValue.OPERACI_N_PRESENCIAL
                ),
            )
        elif self.doc_type == 4:
            dtip.gCamAE = self._build_gCamAE(self.data.get("autofactura") or {})
        elif self.doc_type in (5, 6):
            mot_emi = int(self.data.get("motivoEmision") or 1)
            dtip.gCamNCDE = TgCamNcde(
                iMotEmi=str(mot_emi),
                dDesMotEmi=_MOT_EMI_DESC[mot_emi],
            )
        elif self.doc_type == 7:
            dtip.gCamNRE = self._build_gCamNRE(self.data.get("remision") or {})

        # E7: la condición de la operación solo va en factura y autofactura
        if self.doc_type in (1, 4):
            cond = self.data.get("condicion", {})
            cond_ope = cond.get("tipo", 1)
            cam_cond = TgCamCond(
                iCondOpe=cond_ope,
                dDCondOpe=_COND_OPE_DESC.get(cond_ope, TdDcondOpe.CONTADO),
            )
            if cond_ope == 1:
                cam_cond.gPaConEIni = self._build_gPaConEIni(cond)
            elif cond_ope == 2:
                cam_cond.gPagCred = self._build_gPagCred(cond)
            dtip.gCamCond = cam_cond

        dtip.gCamItem = self._build_gCamItems()
        return dtip

    def _build_gCamNRE(self, remision):
        motivo = int(remision.get("motivo") or 1)
        responsable = int(remision.get("responsable") or 1)
        nre = TgCamNre(
            iMotEmiNR=TiMotivTras(motivo),
            # 99 = otro motivo: la descripción es libre
            dDesMotEmiNR=_MOT_NRE_DESC.get(motivo) or remision.get("motivoDescripcion"),
            iRespEmiNR=TiRespEmiNr(responsable),
            dDesRespEmiNR=_RESP_NRE_DESC[responsable],
            dKmR=int(remision.get("kilometros") or 0) or None,
        )
        if remision.get("fechaEstimada"):
            nre.dFecEm = remision["fechaEstimada"]
        if remision.get("costoFlete"):
            nre.cPreFle = _dec(remision["costoFlete"])
        return nre

    def _build_gPaConEIni(self, cond):
        entregas = cond.get("entregas", [])
        result = []
        for entrega in entregas:
            tipo_pago = entrega.get("tipo", 1)
            currency_name = entrega.get("moneda", "PYG")
            pag_cont = TgPagCont(
                iTiPago=TiTiPago(tipo_pago),
                dDesTiPag=_TIP_PAGO_DESC.get(tipo_pago, TdDesTiPagValue.EFECTIVO),
                dMonTiPag=Decimal(str(entrega.get("monto", 0))),
                cMoneTiPag=_get_currency_enum(currency_name),
                dDMoneTiPag=_get_currency_desc(currency_name),
            )
            if currency_name != "PYG" and self.exchange_rate:
                pag_cont.dTiCamTiPag = self.exchange_rate
            result.append(pag_cont)
        return result

    def _build_gPagCred(self, cond):
        credito = cond.get("credito", {})
        tipo_cred = credito.get("tipo", 1)
        pag_cred = TgPagCred(
            iCondCred=TgPagCredICondCred(tipo_cred),
            dDCondCred=(TdDcondCred.PLAZO if tipo_cred == 1 else TdDcondCred.CUOTA),
        )
        if credito.get("plazo"):
            pag_cred.dPlazoCre = credito["plazo"]
        if credito.get("cuotas"):
            pag_cred.dCuotas = credito["cuotas"]
        cuotas_list = []
        for cuota in credito.get("infoCuotas", []):
            g_cuota = TgCuotas(
                cMoneCuo=_get_currency_enum(cuota.get("moneda", "PYG")),
                dDMoneCuo=_get_currency_desc(cuota.get("moneda", "PYG")),
                dMonCuota=Decimal(str(cuota.get("monto", 0))),
            )
            if cuota.get("vencimiento"):
                g_cuota.dVencCuo = cuota["vencimiento"]
            cuotas_list.append(g_cuota)
        if cuotas_list:
            pag_cred.gCuotas = cuotas_list
        return pag_cred

    def _build_gCamAE(self, afe_data):
        naturaleza = int(afe_data.get("naturalezaVendedor") or 1)
        tipo_doc = int(afe_data.get("tipoDocumentoVendedor") or 1)
        dep_ven, des_dep_ven = self._department(afe_data.get("departamentoVendedor"))
        dep_prov, des_dep_prov = self._department(afe_data.get("departamentoProvision"))
        return TgCamAe(
            iNatVen=str(naturaleza),
            dDesNatVen=_NAT_VEN_DESC[naturaleza],
            iTipIDVen=str(tipo_doc),
            dDTipIDVen=_TIP_DOC_ID_DESC[tipo_doc],
            dNumIDVen=_doc_id(afe_data.get("numeroDocumentoVendedor")),
            dNomVen=afe_data.get("nombreVendedor") or None,
            dDirVen=afe_data.get("direccionVendedor") or None,
            dNumCasVen=_house_number(afe_data.get("numeroCasaVendedor")),
            cDepVen=dep_ven,
            dDesDepVen=des_dep_ven,
            cCiuVen=int(afe_data.get("ciudadVendedor") or 0) or None,
            dDesCiuVen=_catalog_text(afe_data.get("ciudadVendedorDescripcion")),
            dDirProv=afe_data.get("direccionProvision") or None,
            cDepProv=dep_prov,
            dDesDepProv=des_dep_prov,
            cCiuProv=int(afe_data.get("ciudadProvision") or 0) or None,
            dDesCiuProv=_catalog_text(afe_data.get("ciudadProvisionDescripcion")),
        )

    def _build_gTransp(self, transp_data):
        mod_trans = int(transp_data.get("modalidad") or 1)
        tip_trans = int(transp_data.get("tipo") or 0)
        resp_flete = int(transp_data.get("responsableFlete") or 0)
        cond_neg = transp_data.get("condicionNegociacion")
        transp = TgTransp(
            iTipTrans=TiTtrans(tip_trans) if tip_trans else None,
            dDesTipTrans=_TIP_TRANS_DESC[tip_trans] if tip_trans else None,
            iModTrans=TiModTrans(mod_trans),
            dDesModTrans=_MOD_TRANS_DESC[mod_trans],
            iRespFlete=TiRespFlete(resp_flete) if resp_flete else None,
            cCondNeg=TcCondNeg(cond_neg) if cond_neg else None,
            dNuManif=transp_data.get("numeroManifiesto") or None,
            dNuDespImp=transp_data.get("numeroDespachoImportacion") or None,
            dFinTras=transp_data.get("fechaFin") or None,
        )
        if transp_data.get("paisDestino"):
            transp.cPaisDest = transp_data["paisDestino"]
            transp.dDesPaisDest = transp_data.get("paisDestinoDescripcion")
        if transp_data.get("fechaInicio"):
            transp.dIniTras = XmlDate.from_string(transp_data["fechaInicio"])
        if transp_data.get("salida"):
            transp.gCamSal = self._build_local(TgCamSal, "Sal", transp_data["salida"])
        transp.gCamEnt = [
            self._build_local(TgCamEnt, "Ent", entrega)
            for entrega in transp_data.get("entregas", [])
        ]
        transp.gVehTras = [
            self._build_gVehTras(vehiculo)
            for vehiculo in transp_data.get("vehiculos", [])
        ]
        if transp_data.get("transportista"):
            transp.gCamTrans = self._build_gCamTrans(transp_data["transportista"])
        return transp

    def _build_local(self, binding, suffix, local):
        """Local de salida (gCamSal) o de entrega (gCamEnt): mismos campos con
        distinto sufijo."""
        department, department_desc = self._department(local.get("departamento"))
        values = {
            "dDirLoc": local.get("direccion") or None,
            "dNumCas": _house_number(local.get("numeroCasa")),
            "cDep": department,
            "dDesDep": department_desc,
            "cCiu": int(local.get("ciudad") or 0) or None,
            "dDesCiu": _catalog_text(local.get("ciudadDescripcion")),
        }
        return binding(**{f"{name}{suffix}": value for name, value in values.items()})

    def _build_gVehTras(self, vehiculo):
        # 1 = número de identificación (chasis), 2 = matrícula
        tipo_ident = str(vehiculo.get("tipoIdentificacion") or 2)
        numero = re.sub(r"[\s-]", "", vehiculo.get("numero") or "").upper() or None
        return TgVehTras(
            dTiVehTras=vehiculo.get("tipo") or None,
            dMarVeh=vehiculo.get("marca") or None,
            dTipIdenVeh=tipo_ident,
            dNroIDVeh=numero if tipo_ident == "1" else None,
            dNroMatVeh=numero if tipo_ident == "2" else None,
            dAdicVeh=vehiculo.get("datosAdicionales") or None,
            dNroVuelo=vehiculo.get("numeroVuelo") or None,
        )

    def _build_gCamTrans(self, transportista):
        trans = TgCamTrans(
            iNatTrans=str(transportista.get("naturaleza") or 1),
            dNomTrans=transportista.get("nombre") or None,
            dNumIDChof=_doc_id(transportista.get("choferDocumento")),
            dNomChof=transportista.get("choferNombre") or None,
            dDomFisc=transportista.get("direccion") or None,
            dDirChof=transportista.get("choferDireccion") or None,
        )
        if trans.iNatTrans == "1":
            trans.dRucTrans = transportista.get("ruc") or None
            trans.dDVTrans = transportista.get("dv") or None
        elif transportista.get("documentoTipo"):
            tipo_doc = int(transportista["documentoTipo"])
            trans.iTipIDTrans = str(tipo_doc)
            trans.dDTipIDTrans = _TIP_DOC_ID_DESC[tipo_doc]
            trans.dNumIDTrans = _doc_id(transportista.get("documentoNumero"))
        return trans

    def _build_gCamItems(self):
        items = []
        for item_data in self.data.get("items", []):
            unidad = int(item_data.get("unidadMedida") or 77)
            item = TgCamItem(
                dCodInt=item_data.get("codigo", ""),
                dDesProSer=item_data.get("descripcion", ""),
                cUniMed=TcUniMed(unidad),
                dDesUniMed=_UNI_MED_DESC[unidad],
                dCantProSer=_dec(item_data.get("cantidad", 1)),
            )
            # La nota de remisión no lleva precios (E720) ni IVA (E730); la
            # autofactura lleva precios pero no IVA.
            if self.doc_type != 7:
                item.gValorItem = self._build_gValorItem(item_data)
            if self.doc_type not in (4, 7):
                item.gCamIVA = self._build_gCamIVA(item_data)
            if item_data.get("ncm"):
                item.dNCM = item_data["ncm"]
            if item_data.get("informacionAdicional"):
                item.dInfItem = item_data["informacionAdicional"]
            rastreo = item_data.get("rastreo")
            if rastreo:
                item.gRasMerc = TgRasMerc(
                    dNumLote=rastreo.get("lote") or None,
                    dVencMerc=rastreo.get("vencimiento") or None,
                    dNSerie=rastreo.get("serie") or None,
                )
            items.append(item)
        return items

    def _build_gValorItem(self, item_data):
        """Importes del ítem: E727 = E721 · cantidad y
        EA008 = (E721 - EA002) · cantidad."""
        precio = _dec(item_data.get("precioUnitario"))
        cantidad = _dec(item_data.get("cantidad", 1))
        descuento = _dec(item_data.get("descuento"))
        if item_data.get("totalItem") is not None:
            total = _dec(item_data["totalItem"])
        else:
            total = _dec((precio - descuento) * cantidad, 4)
        if self.doc_type == 4 and descuento:
            # La autofactura no admite descuentos: se informa el precio neto
            precio = _dec(precio - descuento)
            descuento = Decimal(0)
        resta = TgValorRestaItem(
            dDescItem=descuento,
            dTotOpeItem=total,
        )
        if descuento:
            porcentaje = item_data.get("porcentajeDescuento")
            resta.dPorcDesIt = _dec(porcentaje or descuento * 100 / precio)
        valor = TgValorItem(
            dPUniProSer=precio,
            # 4 decimales: absorbe el residuo del precio unitario redondeado
            dTotBruOpeItem=_dec(precio * cantidad, 4),
            gValorRestaItem=resta,
        )
        if self.currency != "PYG" and self.exchange_condition == 2:
            valor.dTiCamIt = self.exchange_rate
            resta.dTotOpeGs = _dec(total * self.exchange_rate, 0)
        return valor

    def _build_gCamIVA(self, item_data):
        iva_tipo = item_data.get("ivaTipo", 1)
        return TgCamIva(
            iAfecIVA=iva_tipo,
            dDesAfecIVA=_AFEC_IVA_DESC.get(iva_tipo, TdDesAfecIva.GRAVADO_IVA),
            dPropIVA=_dec(item_data.get("ivaBase", 100)),
            dTasaIVA=int(item_data.get("iva", 10)),
            dBasGravIVA=_dec(item_data.get("baseGravada")),
            dLiqIVAItem=_dec(item_data.get("liquidacionIva")),
            # E737: distinto de cero solo en gravado parcial
            dBasExe=_dec(item_data.get("baseExenta") if iva_tipo == 4 else 0),
        )

    def _build_gTotSub(self):
        totales = self.data.get("totales", {})
        total_operacion = _dec(totales.get("totalOperacion"))
        descuento = _dec(totales.get("totalDescuento") if self.doc_type != 4 else 0)
        # F013 solo resta: un redondeo hacia arriba no se puede informar
        redondeo = max(Decimal(0), -_dec(totales.get("redondeo")))
        total_general = total_operacion - redondeo
        cero = Decimal(0)
        tot = TgTotSub(
            dTotOpe=total_operacion,
            dTotDesc=descuento,
            dTotDescGlotem=cero,
            dTotAntItem=cero,
            dTotAnt=cero,
            dPorcDescTotal=cero,
            dDescTotal=descuento,
            dAnticipo=cero,
            dRedon=redondeo,
            dTotGralOpe=total_general,
        )
        # La autofactura no discrimina IVA
        if self.doc_type != 4:
            tot.dSubExe = _dec(totales.get("totalExento"))
            tot.dSubExo = _dec(totales.get("totalExonerado"))
            tot.dSub5 = _dec(totales.get("totalGravado5"))
            tot.dSub10 = _dec(totales.get("totalGravado10"))
            tot.dIVA5 = _dec(totales.get("liquidacionIva5"))
            tot.dIVA10 = _dec(totales.get("liquidacionIva10"))
            tot.dTotIVA = _dec(totales.get("totalIva"))
            tot.dBaseGrav5 = _dec(totales.get("baseGravada5"))
            tot.dBaseGrav10 = _dec(totales.get("baseGravada10"))
            tot.dTBasGraIVA = _dec(totales.get("totalBaseGravada"))
        # F023: total en guaraníes, solo si la operación es en otra moneda
        if self.currency != "PYG":
            if self.exchange_condition == 2:
                tot.dTotalGs = sum(
                    (
                        item.gValorItem.gValorRestaItem.dTotOpeGs
                        for item in self._build_gCamItems()
                    ),
                    cero,
                )
            else:
                tot.dTotalGs = _dec(total_general * self.exchange_rate, 0)
        return tot

    def _build_gCamDEAsoc(self, docs):
        result = []
        for doc in docs:
            tipo = int(doc.get("tipoAsociacion") or 1)
            asoc = TgCamDeasoc(iTipDocAso=tipo, dDesTipDocAso=_TIP_DOC_ASO_DESC[tipo])
            if tipo == 1:
                asoc.dCdCDERef = doc.get("cdc")
            elif tipo == 2:
                tipo_impreso = int(doc.get("tipoDocumentoImpreso") or 1)
                if tipo_impreso not in _TIPO_DOC_IMPRESO_DESC:
                    raise ValueError(
                        "SIFEN no admite un comprobante de retención como "
                        "documento impreso asociado."
                    )
                asoc.dNTimDI = doc.get("timbrado")
                asoc.dEstDocAso = doc.get("establecimiento")
                asoc.dPExpDocAso = doc.get("punto")
                asoc.dNumDocAso = str(doc.get("numero") or "").zfill(7)
                asoc.iTipoDocAso = TiTipoDoc(tipo_impreso)
                asoc.dDTipoDocAso = _TIPO_DOC_IMPRESO_DESC[tipo_impreso]
                asoc.dFecEmiDI = doc.get("fecha") or None
            else:
                tipo_cons = int(doc.get("constanciaTipo") or 1)
                asoc.iTipCons = TdTipCons(tipo_cons)
                asoc.dDesTipCons = _TIP_CONS_DESC[tipo_cons]
                asoc.dNumCons = doc.get("constanciaNumero") or None
                asoc.dNumControl = doc.get("constanciaControl") or None
            result.append(asoc)
        return result
