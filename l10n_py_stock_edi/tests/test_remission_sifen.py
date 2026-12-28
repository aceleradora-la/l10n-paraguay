# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""De la entrega al XML firmado, validado contra el XSD v150 (requiere el
conector directo ``l10n_py_edi_sifen``)."""

from lxml import etree

from odoo.tests import tagged

from odoo.addons.l10n_py_edi_base.tests.common import L10nPyEdiCommon
from odoo.addons.l10n_py_stock.tests.common import RemissionMixin

_NS = {"s": "http://ekuatia.set.gov.py/sifen/xsd"}


@tagged("post_install", "-at_install")
class TestRemissionSifen(RemissionMixin, L10nPyEdiCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if "l10n_py_csc" not in cls.env["l10n_py.edi.connector"]._fields:
            cls.skipTest(cls, "l10n_py_edi_sifen no está instalado")
        from odoo.addons.l10n_py_edi_sifen.tests.test_sifen_documents import (
            _XSD,
            TestSifenDocuments,
        )

        cls.schema = etree.XMLSchema(etree.parse(_XSD))
        cls.company.partner_id.write(
            {
                "l10n_py_ruc": cls.company.l10n_py_ruc,
                "phone": "021 555 555",
                "email": "empresa@test.com.py",
                "is_company": True,
            }
        )
        cls.company.write(
            {
                "l10n_py_certificate": TestSifenDocuments._create_certificate(),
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
        cls._setup_remission(mode="electronic")

    def _issue(self, remission):
        """Emite sin transmitir y devuelve el XML validado contra el XSD."""
        self.patch(
            type(self.connector),
            "send_document",
            lambda connector, data: connector._make_result(
                "processing", documents=[{}]
            ),
        )
        remission.action_issue()
        xml = remission._edi_payload()["xmlFirmado"]
        root = etree.fromstring(xml.encode())
        self.schema.validate(root)
        self.assertFalse(self.schema.error_log, xml)
        return root

    def _text(self, root, name):
        return [node.text for node in root.iterfind(f".//s:{name}", _NS)]

    def test_sale_delivery(self):
        picking = self._create_picking(
            quantity=3, serials=[f"HIK-{i:08d}" for i in range(80)]
        )
        remission = self._create_remission(
            picking, cold_chain=True, note="Entregar\nde mañana"
        )
        root = self._issue(remission)
        self.assertEqual(remission.l10n_py_cdc[:2], "07")
        self.assertEqual(self._text(root, "iMotEmiNR"), ["1"])
        self.assertEqual(self._text(root, "dKmR"), ["25"])
        self.assertEqual(
            self._text(root, "dNomEmi"),
            ["DE generado en ambiente de prueba - sin valor comercial ni fiscal"],
        )
        self.assertEqual(
            self._text(root, "dInfoFisc"), ["Mercaderías con cadena de Frío"]
        )
        self.assertEqual(self._text(root, "dInfoEmi"), ["Entregar de mañana"])
        self.assertEqual(self._text(root, "dDirLocEnt"), ["Ruta 7 km 4"])
        self.assertEqual(self._text(root, "dNroMatVeh"), ["ABCD123"])
        self.assertEqual(self._text(root, "dNumIDChof"), ["3456789"])
        self.assertIn("HIK-00000079", " ".join(self._text(root, "dInfItem")))
        self.assertEqual(sum(float(qty) for qty in self._text(root, "dCantProSer")), 83)

    def test_transport_company_and_single_serial(self):
        remission = self._create_remission(
            self._create_picking(quantity=0, serials=("SN-1",)),
            transport_type="2",
            carrier_id=self.carrier.id,
            freight_amount=150000,
        )
        root = self._issue(remission)
        self.assertEqual(self._text(root, "dNomTrans"), ["Transportes Guaraní SA"])
        self.assertEqual(self._text(root, "dRucTrans"), ["80054321"])
        self.assertEqual(self._text(root, "cPreFle"), ["150000"])
        self.assertEqual(self._text(root, "dNSerie"), ["SN-1"])

    def test_between_company_premises(self):
        internal = self.warehouse.int_type_id
        internal.write(
            {
                "active": True,
                "l10n_py_remission_mode": "electronic",
                "l10n_py_remission_authorization_id": self.remission_auth.id,
                "l10n_py_remission_vehicle_id": self.vehicle.id,
            }
        )
        other = self.env["stock.warehouse"].create(
            {
                "name": "Sucursal",
                "code": "SUC",
                "company_id": self.company.id,
                "partner_id": self.delivery_address.id,
            }
        )
        picking = self._create_picking(
            picking_type=internal, destination=other.lot_stock_id, partner_id=False
        )
        root = self._issue(self._create_remission(picking))
        self.assertEqual(self._text(root, "iMotEmiNR"), ["7"])
        self.assertEqual(self._text(root, "dRucRec"), self._text(root, "dRucEm"))

    def test_export_by_air(self):
        self.customer.write(
            {
                "country_id": self.env.ref("base.br").id,
                "state_id": False,
                "city_id": False,
                "vat": False,
                "l10n_py_taxpayer_type": "2",
                "l10n_py_doc_type": "2",
                "l10n_py_doc_number": "BR123456",
            }
        )
        remission = self._create_remission(
            motive="3", transport_mode="3", flight_number="JJ8045"
        )
        root = self._issue(remission)
        self.assertEqual(self._text(root, "cPaisDest"), ["BRA"])
        self.assertEqual(self._text(root, "dNroVuelo"), ["JJ8045"])
