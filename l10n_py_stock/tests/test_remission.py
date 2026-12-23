# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user

from .common import RemissionMixin


@tagged("post_install", "-at_install")
class TestRemission(RemissionMixin, TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create(
            {
                "name": "Remisiones SRL",
                "country_id": cls.env.ref("base.py").id,
                "currency_id": cls.env.ref("base.PYG").id,
                "street": "Avda. Mariscal López 3456",
            }
        )
        cls.company.partner_id.write(
            {
                "vat": "80009401",
                "l10n_latam_identification_type_id": cls.env.ref(
                    "l10n_py_base.it_ruc"
                ).id,
                "state_id": cls.env.ref("l10n_py_base.state_py_asuncion").id,
                "city_id": cls.env.ref("l10n_py_base.city_py_asuncion").id,
            }
        )
        cls.env.user.company_ids |= cls.company
        cls.env.user.company_id = cls.company
        cls.env = cls.env(
            context=dict(cls.env.context, allowed_company_ids=cls.company.ids)
        )
        cls._setup_remission()

    def _html(self, remission):
        report = remission._get_report()
        return report._render_qweb_html(report.report_name, remission.ids)[0].decode()

    # --- borrador -------------------------------------------------------

    def test_defaults_from_delivery(self):
        remission = self._create_remission()
        self.assertEqual(remission.partner_id, self.customer)
        self.assertEqual(remission.delivery_partner_id, self.delivery_address)
        self.assertEqual(remission.departure_partner_id, self.company.partner_id)
        self.assertEqual(remission.motive, "1")
        self.assertEqual(remission.vehicle_ids, self.vehicle)
        self.assertEqual(remission.driver_id, self.driver)
        self.assertEqual(remission.freight_payer, "5")
        today = self.Remission._today()
        self.assertEqual(remission.estimated_invoice_date.month, today.month)
        self.assertNotEqual(
            (remission.estimated_invoice_date + timedelta(days=1)).month, today.month
        )

    def test_draft_is_reused_and_prepared_before_validation(self):
        picking = self._create_picking(validate=False)
        remission = self._create_remission(picking)
        self.assertEqual(picking.action_l10n_py_remission()["res_id"], remission.id)
        with self.assertRaisesRegex(UserError, "Valide la operación"):
            remission.action_issue()
        picking.move_ids.picked = True
        picking._action_done()
        remission.action_issue()
        self.assertEqual(remission.state, "issued")

    def test_kilometers_from_previous_remission(self):
        self._create_remission()
        picking = self._create_picking()
        remission = self.Remission.browse(picking.action_l10n_py_remission()["res_id"])
        self.assertEqual(remission.kilometers, 25)

    def test_internal_transfer_between_warehouses(self):
        other = self.env["stock.warehouse"].create(
            {
                "name": "Sucursal",
                "code": "SUC",
                "company_id": self.company.id,
                "partner_id": self.delivery_address.id,
            }
        )
        internal = self.warehouse.int_type_id
        internal.write(
            {
                "active": True,
                "l10n_py_remission_mode": "autoprinted",
                "l10n_py_remission_authorization_id": self.remission_auth.id,
            }
        )
        picking = self._create_picking(
            picking_type=internal, destination=other.lot_stock_id, partner_id=False
        )
        remission = self._create_remission(picking)
        self.assertEqual(remission.motive, "7")
        self.assertEqual(remission.partner_id, self.company.partner_id)
        self.assertEqual(remission.delivery_partner_id, self.delivery_address)

    def test_picking_type_without_mode(self):
        self.picking_type.l10n_py_remission_mode = False
        with self.assertRaisesRegex(UserError, "no emite"):
            self._create_picking().action_l10n_py_remission()

    def test_stock_user_can_issue(self):
        user = new_test_user(
            self.env,
            login="deposito_py",
            groups="stock.group_stock_user",
            company_id=self.company.id,
            company_ids=[(6, 0, self.company.ids)],
        )
        picking = self._create_picking().with_user(user)
        remission = (
            self.env["l10n_py.remission"]
            .with_user(user)
            .browse(picking.action_l10n_py_remission()["res_id"])
        )
        remission.kilometers = 10
        remission.action_issue()
        self.assertEqual(remission.name, "001-002-0000101")
        self.assertIn("NOTA DE REMISIÓN", self._html(remission))

    # --- validaciones ---------------------------------------------------

    def test_missing_data_is_listed(self):
        remission = self._create_remission(
            kilometers=0, vehicle_ids=[(5, 0, 0)], driver_id=False
        )
        with self.assertRaises(UserError) as error:
            remission.action_issue()
        for text in ("kilómetros", "vehículo", "chofer"):
            self.assertIn(text, str(error.exception))
        self.assertEqual(remission.state, "draft")
        self.assertFalse(remission.number_first)

    def test_third_party_carrier_required(self):
        remission = self._create_remission(transport_type="2")
        self.assertEqual(remission.freight_payer, "1")
        with self.assertRaisesRegex(UserError, "transportista"):
            remission.action_issue()

    def test_dates(self):
        remission = self._create_remission()
        remission.date_end = remission.date_start - timedelta(days=1)
        with self.assertRaisesRegex(UserError, "antes de empezar"):
            remission.action_issue()

    def test_expired_authorization(self):
        remission = self._create_remission()
        today = self.Remission._today()
        self.remission_auth.write(
            {
                "date_from": today - timedelta(days=60),
                "date_to": today - timedelta(days=2),
            }
        )
        with self.assertRaisesRegex(ValidationError, "vencido"):
            remission.action_issue()

    def test_authorization_of_other_document(self):
        invoice_auth = self.remission_auth.copy(
            {"l10n_latam_document_type_id": self.env.ref("l10n_py_account.dc_py_f").id}
        )
        with self.assertRaisesRegex(ValidationError, "no es de notas"):
            self.picking_type.l10n_py_remission_authorization_id = invoice_auth

    def test_vehicle_identification(self):
        with self.assertRaises(ValidationError):
            self.vehicle.number = "ABCD12345"
        self.vehicle.write({"identification_type": "1", "number": "9BWZZZ377VT004251"})
        with self.assertRaises(ValidationError):
            self.vehicle.vehicle_type = "Van"

    # --- numeración -----------------------------------------------------

    def test_numbering_follows_authorization(self):
        first = self._create_remission()
        second = self._create_remission()
        first.action_issue()
        second.action_issue()
        self.assertEqual(first.name, "001-002-0000101")
        self.assertEqual(second.name, "001-002-0000102")
        self.remission_auth.invalidate_recordset()
        self.assertEqual(self.remission_auth.next_number, 103)
        self.assertEqual(self.remission_auth.used_numbers, 2)
        with self.assertRaisesRegex(ValidationError, "remisión"):
            self.remission_auth.check_number_available(102)

    def test_range_exhausted(self):
        self.remission_auth.invoice_number_to = 102
        for _i in range(2):
            self._create_remission().action_issue()
        with self.assertRaisesRegex(ValidationError, "fuera del rango"):
            self._create_remission().action_issue()

    def test_cancel_keeps_number(self):
        picking = self._create_picking()
        remission = self._create_remission(picking)
        remission.action_issue()
        with self.assertRaises(UserError):
            remission.unlink()
        wizard = self.env["l10n_py.remission.cancel"].create(
            {"remission_id": remission.id, "reason": "Papel dañado"}
        )
        wizard.action_confirm()
        self.assertEqual(remission.state, "cancelled")
        self.assertFalse(picking.l10n_py_remission_id)
        new = self.Remission.browse(picking.action_l10n_py_remission()["res_id"])
        self.assertEqual(new.state, "draft")
        self.assertEqual(new.vehicle_ids, self.vehicle)
        self.assertEqual(new.kilometers, 25)
        new.action_issue()
        self.assertEqual(new.name, "001-002-0000102")
        self.assertEqual(picking.l10n_py_remission_id, new)

    # --- impresión ------------------------------------------------------

    def test_autoprinted_content_and_copies(self):
        picking = self._create_picking(quantity=2, serials=("SN-1", "SN-2"))
        remission = self._create_remission(picking, cold_chain=True)
        remission.action_issue()
        html = self._html(remission)
        for text in (
            "16543210",
            "001-002-0000101",
            "80009401-",
            "Destinatario de las mercaderías",
            "Copia para la Administración Tributaria",
            "Traslado por venta",
            "Factura a emitir, a más tardar el",
            "Mercaderías con cadena de Frío",
            "[VT1] Visor térmico",
            "SN-1, SN-2",
            "ABCD123",
            "3456789",
        ):
            self.assertIn(text, html)
        self.assertNotIn("[VT1] [VT1]", html)
        self.assertNotIn("Copia para el transportista", html)
        self.assertEqual(len(remission._get_copies()), 3)

    def test_transport_company_copy(self):
        remission = self._create_remission(
            transport_type="2", carrier_id=self.carrier.id, freight_amount=150000
        )
        remission.action_issue()
        html = self._html(remission)
        self.assertIn("Copia para el transportista", html)
        self.assertIn("Transportes Guaraní SA", html)

    def test_goods_are_frozen_when_issued(self):
        remission = self._create_remission()
        remission.action_issue()
        self.goods.name = "Otro nombre"
        self.assertIn("Mira telescópica", self._html(remission))

    def test_preprinted_takes_one_number_per_sheet(self):
        self.picking_type.write(
            {"l10n_py_remission_mode": "preprinted", "l10n_py_remission_copies": 2}
        )
        self.picking_type.l10n_py_remission_lines_per_sheet = 2
        picking = self._create_picking(serials=[f"SERIE-{i:010d}" for i in range(12)])
        remission = self._create_remission(picking)
        sheets = remission._get_sheets()
        self.assertGreater(len(sheets), 1)
        remission.action_issue()
        self.assertEqual(remission.number_first, 101)
        self.assertEqual(remission.number_last, 100 + len(sheets))
        html = self._html(remission)
        self.assertEqual(html.count("padding-top: 50mm"), len(sheets) * 2)
        for text in ("16543210", "001-002-", "NOTA DE REMISIÓN", "Unidad</th>"):
            self.assertNotIn(text, html)
        self.assertIn("Armería del Este SA", html)
        following = self._create_remission()
        following.action_issue()
        self.assertEqual(following.number_first, remission.number_last + 1)

    def test_preprinted_manual_number(self):
        self.picking_type.l10n_py_remission_mode = "preprinted"
        remission = self._create_remission(manual_number=150)
        remission.action_issue()
        self.assertEqual(remission.name, "001-002-0000150")
        repeated = self._create_remission(manual_number=150)
        with self.assertRaisesRegex(ValidationError, "ya fue utilizado"):
            repeated.action_issue()
