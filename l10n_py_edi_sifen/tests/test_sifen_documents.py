# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""De la factura de Odoo al XML firmado, validado contra el XSD v150 del SET
(el que distribuye la librería ``sifen``)."""

import base64
from datetime import date, datetime, timedelta
from pathlib import Path

import pysifen
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from lxml import etree

from odoo.tests.common import tagged

from odoo.addons.l10n_py_edi_base.tests.common import L10nPyEdiCommon

_XSD = (
    Path(pysifen.__path__[0]) / "de" / "schemas" / "v150" / "siRecepDE_v150.xsd"
).as_posix()
_NS = {"s": "http://ekuatia.set.gov.py/sifen/xsd"}
_CDC = "01800094017001001000000112026091512345678901"


@tagged("post_install", "-at_install")
class TestSifenDocuments(L10nPyEdiCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.schema = etree.XMLSchema(etree.parse(_XSD))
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
                "l10n_py_certificate": cls._create_certificate(),
                "l10n_py_certificate_password": "test",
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

    @staticmethod
    def _create_certificate():
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test")])
        now = datetime(2025, 1, 1)
        certificate = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(1)
            .not_valid_before(now)
            .not_valid_after(now + timedelta(days=3650))
            .sign(key, hashes.SHA256())
        )
        return base64.b64encode(
            pkcs12.serialize_key_and_certificates(
                b"test",
                key,
                certificate,
                None,
                serialization.BestAvailableEncryption(b"test"),
            )
        )

    def _signed_xml(self, move):
        """XML que se transmitiría: firmado, con QR y válido según el XSD."""
        self.assertEqual(move._l10n_py_check_edi_constraints(), [])
        connector = self.connector
        signed = connector.sign_document(move._prepare_edi_document_data())["xml"]
        root = etree.fromstring(signed.encode())
        self.schema.validate(root)
        self.assertFalse(self.schema.error_log, signed)
        return root

    def _text(self, root, name):
        """Textos de todos los elementos ``name``."""
        return [node.text for node in root.iterfind(f".//s:{name}", _NS)]

    def _create_transport(self, move, **vals):
        values = {
            "move_id": move.id,
            "transport_type": "1",
            "freight_responsibility": "5",
            "transport_start_date": date.today(),
            "transport_end_date": date.today() + timedelta(days=1),
            "departure_address": "Depósito Central",
            "departure_department": 1,
            "departure_city": 1,
            "departure_city_name": "ASUNCION (DISTRITO)",
            "transporter_nature": "1",
            "transporter_name": "Transportes Test SA",
            "transporter_ruc": "80028061",
            "transporter_dv": "0",
            "transporter_address": "Ruta 2 km 10",
            "driver_doc_number": "1.234.567",
            "driver_name": "Pedro Gómez",
            "driver_address": "Calle 9",
            "vehicle_ids": [
                (
                    0,
                    0,
                    {
                        "vehicle_type": "Camión",
                        "brand": "Scania",
                        "plate_number": "ABC-123",
                    },
                )
            ],
            "delivery_ids": [
                (
                    0,
                    0,
                    {
                        "address": "Sucursal Este",
                        "house_number": 45,
                        "department": 11,
                        "city": 3383,
                        "city_name": "Ciudad del Este",
                    },
                )
            ],
        }
        values.update(vals)
        move.l10n_py_transport_id = self.env["l10n_py.transport"].create(values)

    def _create_remision(self, **vals):
        values = {
            "l10n_py_nre_motive": "7",
            "l10n_py_nre_km": 330,
        }
        values.update(vals)
        move = self._create_invoice(
            partner=self.company.partner_id, doc_type=self.doc_types["7"], **values
        )
        return move

    # ============== Factura ==============

    def test_factura(self):
        root = self._signed_xml(self._create_invoice())
        self.assertEqual(root.tag, f"{{{_NS['s']}}}rDE")
        self.assertEqual(self._text(root, "dDesDepEmi"), ["PTE. HAYES"])
        self.assertEqual(self._text(root, "dTotGralOpe"), ["110000"])
        self.assertEqual(self._text(root, "dTotalGs"), [])

    def test_actividades_economicas(self):
        """Se informan todas, con la principal primero"""
        self.company.l10n_py_economic_activity_ids = [
            (0, 0, {"sequence": 20, "code": "49230", "name": "Transporte de carga"}),
            (0, 0, {"sequence": 1, "code": "10101", "name": "Elaboración"}),
        ]
        root = self._signed_xml(self._create_invoice())
        self.assertEqual(self._text(root, "cActEco"), ["10101", "46510", "49230"])
        self.assertEqual(
            self._text(root, "dDesActEco"),
            ["Elaboración", "Comercio al por mayor", "Transporte de carga"],
        )

    def test_ciudades(self):
        """Código y descripción de la ciudad salen del catálogo SET"""
        self.partner_contribuyente.write(
            {
                "state_id": self.env.ref("l10n_py_base.state_py_alto_parana").id,
                "city_id": self.env.ref("l10n_py_base.city_py_10_01").id,
                "city": "Ciudad del Este",
            }
        )
        root = self._signed_xml(self._create_invoice())
        self.assertEqual(self._text(root, "cCiuEmi"), ["3757"])
        self.assertEqual(
            self._text(root, "dDesCiuEmi"), ["BENJAMIN ACEVAL(MONTE SOCIEDAD"]
        )
        self.assertEqual(self._text(root, "cCiuRec"), ["3428"])
        self.assertEqual(
            self._text(root, "dDesCiuRec"), ["CIUDAD DEL ESTE(PLANTA URBANA)"]
        )

    def test_ciudad_sin_codigo(self):
        city = self.env.ref("l10n_py_base.city_py_06_01")
        self.partner_contribuyente.write(
            {"state_id": city.state_id.id, "city_id": city.id}
        )
        self.assertIn(
            f"La ciudad {city.name} no tiene código SET: cárguelo en la ciudad.",
            self._create_invoice(post=False)._l10n_py_check_edi_constraints(),
        )

    def test_factura_descuento(self):
        move = self._create_invoice(post=False)
        move.invoice_line_ids.write({"discount": 10, "quantity": 2})
        move.action_post()
        root = self._signed_xml(move)
        self.assertEqual(self._text(root, "dPUniProSer"), ["110000"])
        self.assertEqual(self._text(root, "dDescItem"), ["11000"])
        self.assertEqual(self._text(root, "dPorcDesIt"), ["10"])
        self.assertEqual(self._text(root, "dTotBruOpeItem"), ["220000"])
        self.assertEqual(self._text(root, "dTotOpeItem"), ["198000"])
        self.assertEqual(self._text(root, "dTotDesc"), ["22000"])
        self.assertEqual(self._text(root, "dDescTotal"), ["22000"])
        self.assertEqual(self._text(root, "dTotGralOpe"), ["198000"])

    def test_factura_exonerada(self):
        self.tax_exempt.l10n_py_iva_affectation = "2"
        move = self._create_invoice(lines=[(self.product, 1, 50000, self.tax_exempt)])
        root = self._signed_xml(move)
        self.assertEqual(self._text(root, "dSubExo"), ["50000"])
        self.assertEqual(self._text(root, "dSubExe"), ["0"])
        self.assertEqual(self._text(root, "dTotGralOpe"), ["50000"])

    def test_factura_minima_en_cuotas(self):
        """Sin dirección ni producto y con cuotas desiguales, el XML es válido"""
        self.partner_contribuyente.street = False
        term = self.env["account.payment.term"].create(
            {
                "name": "30/70",
                "line_ids": [
                    (0, 0, {"value": "percent", "value_amount": 30, "nb_days": 30}),
                    (0, 0, {"value": "percent", "value_amount": 70, "nb_days": 60}),
                ],
            }
        )
        move = self._create_invoice(post=False, invoice_payment_term_id=term.id)
        move.invoice_line_ids.write({"product_id": False, "name": "Servicio libre"})
        move.invoice_line_ids.price_unit = 110000
        move.action_post()
        root = self._signed_xml(move)
        self.assertEqual(self._text(root, "dDirRec"), [])
        self.assertEqual(self._text(root, "dNumCasRec"), [])
        self.assertEqual(
            self._text(root, "dCodInt"), [f"SERV-{move.invoice_line_ids.id}"]
        )
        self.assertEqual(
            [float(amount) for amount in self._text(root, "dMonCuota")], [33000, 77000]
        )

    def test_factura_usd(self):
        move = self._create_invoice(
            lines=[(self.product, 3, 33.33, self.tax_10)],
            currency_id=self.env.ref("base.USD").id,
            l10n_py_exchange_rate=7300.5,
        )
        root = self._signed_xml(move)
        self.assertEqual(self._text(root, "dTiCam"), ["7300.5"])
        self.assertEqual(self._text(root, "dTotGralOpe"), ["99.99"])
        self.assertEqual(self._text(root, "dTotalGs"), ["729977"])
        self.assertEqual(move.l10n_py_amount_total_pyg, 729977)

    def test_factura_usd_por_item(self):
        move = self._create_invoice(
            lines=[(self.product, 1, 100, self.tax_10)],
            currency_id=self.env.ref("base.USD").id,
            l10n_py_exchange_rate=7300,
            l10n_py_exchange_rate_condition="2",
        )
        root = self._signed_xml(move)
        self.assertEqual(self._text(root, "dTiCam"), [])
        self.assertEqual(self._text(root, "dTiCamIt"), ["7300"])
        self.assertEqual(self._text(root, "dTotOpeGs"), ["730000"])
        self.assertEqual(self._text(root, "dTotalGs"), ["730000"])

    def test_factura_usd_sin_cotizacion(self):
        usd = self.env.ref("base.USD")
        usd.rate_ids.unlink()
        move = self._create_invoice(post=False, currency_id=usd.id)
        self.assertIn(
            "Indique el tipo de cambio a guaraníes: no hay cotización "
            "cargada para USD.",
            move._l10n_py_check_edi_constraints(),
        )

    # ============== Notas de crédito y débito ==============

    def _create_nota(self, code, assoc, **vals):
        return self._create_invoice(
            doc_type=self.doc_types[code],
            move_type="out_refund" if code == "5" else "out_invoice",
            l10n_py_associated_document_ids=[(0, 0, assoc)],
            **vals,
        )

    def test_nota_credito_cdc(self):
        move = self._create_nota(
            "5", {"association_type": "1", "cdc": _CDC}, l10n_py_ncde_motive="2"
        )
        root = self._signed_xml(move)
        self.assertEqual(self._text(root, "dCdCDERef"), [_CDC])
        self.assertEqual(self._text(root, "iMotEmi"), ["2"])
        self.assertEqual(self._text(root, "gCamCond"), [])

    def test_nota_debito_impresa(self):
        move = self._create_nota(
            "6",
            {
                "association_type": "2",
                "timbrado": "12345678",
                "establishment": "001",
                "expedition_point": "002",
                "doc_number": "0000123",
                "doc_type_code": "1",
                "doc_date": date(2026, 1, 15),
            },
        )
        root = self._signed_xml(move)
        self.assertEqual(self._text(root, "dNTimDI"), ["12345678"])
        self.assertEqual(self._text(root, "dEstDocAso"), ["001"])
        self.assertEqual(self._text(root, "dPExpDocAso"), ["002"])
        self.assertEqual(self._text(root, "dNumDocAso"), ["0000123"])
        self.assertEqual(self._text(root, "dDTipoDocAso"), ["Factura"])
        self.assertEqual(self._text(root, "dFecEmiDI"), ["2026-01-15"])

    # ============== Nota de remisión ==============

    def test_remision(self):
        move = self._create_remision()
        self._create_transport(move)
        root = self._signed_xml(move)
        self.assertEqual(self._text(root, "iMotEmiNR"), ["7"])
        self.assertEqual(
            self._text(root, "dDesMotEmiNR"), ["Traslado entre locales de la empresa"]
        )
        self.assertEqual(self._text(root, "dKmR"), ["330"])
        self.assertEqual(self._text(root, "dNroMatVeh"), ["ABC123"])
        self.assertEqual(self._text(root, "dNumIDChof"), ["1234567"])
        self.assertEqual(self._text(root, "dDesDepEnt"), ["ALTO PARANA"])
        for absent in ("gOpeCom", "gCamCond", "gValorItem", "gCamIVA", "gTotSub"):
            self.assertEqual(self._text(root, absent), [], absent)

    def test_remision_transportista_no_contribuyente(self):
        move = self._create_remision(
            l10n_py_nre_motive="99",
            l10n_py_nre_motive_description="Prueba en campo",
        )
        self._create_transport(
            move,
            transporter_nature="2",
            transporter_ruc=False,
            transporter_dv=False,
            transporter_doc_type="1",
            transporter_doc_number="7654321",
        )
        root = self._signed_xml(move)
        self.assertEqual(self._text(root, "dDesMotEmiNR"), ["Prueba en campo"])
        self.assertEqual(self._text(root, "dRucTrans"), [])
        self.assertEqual(self._text(root, "dNumIDTrans"), ["7654321"])

    def test_remision_incompleta(self):
        move = self._create_remision(l10n_py_nre_km=0)
        errors = move._l10n_py_check_edi_constraints()
        self.assertIn("Nota de Remisión: faltan los datos de transporte.", errors)
        self.assertIn(
            "Nota de Remisión: indique los kilómetros estimados (1 a 99999).", errors
        )
        self._create_transport(move, driver_address=False)
        self.assertIn(
            "Nota de Remisión: falta la dirección del chofer.",
            move._l10n_py_check_edi_constraints(),
        )

    # ============== Autofactura ==============

    def _create_autofactura(self, **vals):
        values = {
            "l10n_py_afe_constancia_type": "1",
            "l10n_py_afe_constancia_number": "00012345678",
            "l10n_py_afe_constancia_control": "12345678",
            "l10n_py_afe_vendor_doc_type": "1",
            "l10n_py_afe_vendor_doc_number": "1.234.567",
            "l10n_py_afe_vendor_name": "Juan Pérez",
            "l10n_py_afe_vendor_address": "Calle 1",
            "l10n_py_afe_vendor_department": 4,
            "l10n_py_afe_vendor_city": 1710,
            "l10n_py_afe_vendor_city_name": "Caacupé",
            "l10n_py_afe_provision_address": "Calle 2",
            "l10n_py_afe_provision_department": 4,
            "l10n_py_afe_provision_city": 1710,
            "l10n_py_afe_provision_city_name": "Caacupé",
            "l10n_py_associated_document_ids": [
                (
                    0,
                    0,
                    {
                        "association_type": "3",
                        "constancia_type": "1",
                        "constancia_number": "00012345678",
                    },
                )
            ],
        }
        values.update(vals)
        return self._create_invoice(
            partner=self.partner_no_contribuyente,
            doc_type=self.doc_types["4"],
            **values,
        )

    def test_autofactura(self):
        root = self._signed_xml(self._create_autofactura())
        self.assertEqual(self._text(root, "dDesTiDE"), ["Autofactura electrónica"])
        # receptor: la propia empresa; el vendedor va en gCamAE
        self.assertEqual(self._text(root, "dRucRec"), [self.company.l10n_py_ruc])
        self.assertEqual(self._text(root, "dNomVen"), ["Juan Pérez"])
        self.assertEqual(self._text(root, "dNumIDVen"), ["1234567"])
        self.assertEqual(self._text(root, "dDesCiuVen"), ["CAACUPE"])
        self.assertEqual(self._text(root, "dNumCons"), ["00012345678"])
        self.assertEqual(self._text(root, "dNumControl"), ["12345678"])
        self.assertEqual(self._text(root, "gCamIVA"), [])
        self.assertEqual(self._text(root, "dTotIVA"), [])
        self.assertEqual(self._text(root, "dTotGralOpe"), ["110000"])

    def test_autofactura_incompleta(self):
        move = self._create_autofactura(
            l10n_py_afe_provision_city=0, l10n_py_afe_constancia_control="123"
        )
        errors = move._l10n_py_check_edi_constraints()
        self.assertIn("Autofactura: falta la ciudad de provisión.", errors)
        self.assertIn(
            "Autofactura: el número de control debe tener 8 caracteres.", errors
        )
