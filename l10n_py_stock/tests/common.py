# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Datos de prueba de la nota de remisión, reutilizados por los conectores."""

from datetime import timedelta


class RemissionMixin:
    """Requiere ``cls.company`` (paraguaya) como compañía activa."""

    @classmethod
    def _setup_remission(cls, mode="autoprinted"):
        env = cls.env
        cls.Remission = env["l10n_py.remission"]
        today = cls.Remission._today()
        asuncion = {
            "country_id": env.ref("base.py").id,
            "state_id": env.ref("l10n_py_base.state_py_asuncion").id,
            "city_id": env.ref("l10n_py_base.city_py_asuncion").id,
            "city": "Asunción",
        }
        ruc = env.ref("l10n_py_base.it_ruc").id
        cls.remission_auth = env["account.authorization"].create(
            {
                "name": "16543210",
                "date_from": today - timedelta(days=30),
                "date_to": today + timedelta(days=300),
                "invoice_number_from": 101,
                "invoice_number_to": 500,
                "establishment": "001",
                "expedition_point": "002",
                "l10n_latam_document_type_id": env.ref("l10n_py_account.dc_py_nr").id,
                "company_id": cls.company.id,
            }
        )
        cls.customer = env["res.partner"].create(
            {
                "name": "Armería del Este SA",
                "is_company": True,
                "vat": "80012345",
                "l10n_latam_identification_type_id": ruc,
                "l10n_py_taxpayer_type": "1",
                "street": "Avda. San Blas 100",
                **asuncion,
            }
        )
        cls.delivery_address = env["res.partner"].create(
            {
                "name": "Depósito cliente",
                "parent_id": cls.customer.id,
                "type": "delivery",
                "street": "Ruta 7 km 4",
                **asuncion,
            }
        )
        cls.driver = env["res.partner"].create(
            {
                "name": "Juan Pérez",
                "l10n_py_taxpayer_type": "2",
                "l10n_py_doc_type": "1",
                "l10n_py_doc_number": "3456789",
                "street": "Calle Palma 123",
                **asuncion,
            }
        )
        cls.carrier = env["res.partner"].create(
            {
                "name": "Transportes Guaraní SA",
                "is_company": True,
                "vat": "80054321",
                "l10n_latam_identification_type_id": ruc,
                "l10n_py_taxpayer_type": "1",
                "street": "Avda. Artigas 500",
                **asuncion,
            }
        )
        cls.vehicle = env["l10n_py.vehicle"].create(
            {
                "vehicle_type": "Camioneta",
                "brand": "Toyota",
                "number": "ABCD123",
                "driver_id": cls.driver.id,
            }
        )
        cls.warehouse = env["stock.warehouse"].search(
            [("company_id", "=", cls.company.id)], limit=1
        ) or env["stock.warehouse"].create(
            {"name": "Central", "code": "CEN", "company_id": cls.company.id}
        )
        cls.warehouse.partner_id = cls.company.partner_id
        cls.picking_type = cls.warehouse.out_type_id
        cls.picking_type.write(
            {
                "l10n_py_remission_mode": mode,
                "l10n_py_remission_authorization_id": cls.remission_auth.id,
                "l10n_py_remission_vehicle_id": cls.vehicle.id,
            }
        )
        cls.goods = env["product.product"].create(
            {"name": "Mira telescópica", "default_code": "MT1", "is_storable": True}
        )
        cls.serial_goods = env["product.product"].create(
            {
                "name": "Visor térmico",
                "default_code": "VT1",
                "is_storable": True,
                "tracking": "serial",
            }
        )

    @classmethod
    def _create_picking(cls, quantity=3, serials=(), validate=True, **vals):
        picking_type = vals.pop("picking_type", cls.picking_type)
        location = picking_type.default_location_src_id
        destination = vals.pop("destination", None) or cls.env.ref(
            "stock.stock_location_customers"
        )
        moves = []
        if quantity:
            moves.append((cls.goods, quantity))
        if serials:
            moves.append((cls.serial_goods, len(serials)))
        picking = cls.env["stock.picking"].create(
            {
                "picking_type_id": picking_type.id,
                "partner_id": cls.delivery_address.id,
                "location_id": location.id,
                "location_dest_id": destination.id,
                "move_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.id,
                            "product_uom_qty": qty,
                            "product_uom": product.uom_id.id,
                            "location_id": location.id,
                            "location_dest_id": destination.id,
                        },
                    )
                    for product, qty in moves
                ],
                **vals,
            }
        )
        Quant = cls.env["stock.quant"]
        if quantity:
            Quant._update_available_quantity(cls.goods, location, quantity)
        for serial in serials:
            lot = cls.env["stock.lot"].create(
                {"name": serial, "product_id": cls.serial_goods.id}
            )
            Quant._update_available_quantity(cls.serial_goods, location, 1, lot_id=lot)
        picking.action_confirm()
        picking.action_assign()
        if validate:
            picking.move_ids.picked = True
            picking._action_done()
        return picking

    @classmethod
    def _create_remission(cls, picking=None, **vals):
        picking = picking or cls._create_picking()
        action = picking.action_l10n_py_remission()
        remission = cls.Remission.browse(action["res_id"])
        remission.write({"kilometers": 25, **vals})
        return remission
