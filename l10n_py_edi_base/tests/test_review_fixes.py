# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Regresiones de la revisión de noviembre de 2026: precios sin IVA incluido,
integridad de estados entre Odoo y SIFEN, numeración, contingencia y log."""

from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import L10nPyEdiCommon, MockConnectorMixin

CDC = "01800094017001001000000112026091512345678901"
CDC2 = "01800094017001001000000212026091512345678907"


@tagged("post_install", "-at_install", "l10n_py")
class TestReviewAmounts(L10nPyEdiCommon):
    """El plan de cuentas paraguayo trae impuestos SIN precio incluido."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tax_10_excl = cls._create_tax("IVA 10% s/incl", 10.0)
        cls.tax_10_excl.price_include_override = "tax_excluded"
        cls.tax_5_excl = cls._create_tax("IVA 5% s/incl", 5.0)
        cls.tax_5_excl.price_include_override = "tax_excluded"

    def _item(self, move, index=0):
        return move._prepare_edi_document_data()["items"][index]

    def test_tax_excluded_price_is_sent_with_iva(self):
        move = self._create_invoice(lines=[(self.product, 1, 100000, self.tax_10_excl)])
        self.assertEqual(move.amount_total, 110000)
        item = self._item(move)
        self.assertEqual(item["precioUnitario"], 110000)
        self.assertEqual(item["totalItem"], 110000)
        self.assertEqual(item["baseGravada"], 100000)
        self.assertEqual(item["liquidacionIva"], 10000)
        self.assertEqual(item["baseExenta"], 0)
        totals = move._prepare_edi_document_data()["totales"]
        self.assertEqual(totals["totalGravado10"], 110000)
        self.assertEqual(totals["totalOperacion"], 110000)
        self.assertEqual(totals["totalIva"], 10000)
        self.assertEqual(totals["redondeo"], 0)
        self.assertEqual(totals["totalPYG"], 110000)

    def test_tax_excluded_with_discount_and_quantity(self):
        move = self._create_invoice(
            post=False, lines=[(self.product, 2, 100000, self.tax_10_excl)]
        )
        move.invoice_line_ids.discount = 10.0
        move.action_post()
        self.assertEqual(move.amount_total, 198000)
        item = self._item(move)
        self.assertEqual(item["precioUnitario"], 110000)
        self.assertEqual(item["descuento"], 11000)  # por unidad, con IVA
        self.assertEqual(item["porcentajeDescuento"], 10.0)
        # (precio - descuento) x cantidad = total del ítem (regla 1853)
        self.assertEqual(
            (item["precioUnitario"] - item["descuento"]) * item["cantidad"],
            item["totalItem"],
        )
        self.assertEqual(item["totalItem"], 198000)
        self.assertEqual(move.l10n_py_amount_discount, 22000)
        self.assertEqual(move.l10n_py_total_operation, 198000)

    def test_tax_included_unchanged(self):
        move = self._create_invoice(lines=[(self.product, 3, 110000, self.tax_10)])
        item = self._item(move)
        self.assertEqual(item["precioUnitario"], 110000)
        self.assertEqual(item["totalItem"], 330000)
        self.assertEqual(item["baseGravada"], 300000)

    def test_exempt_base_only_for_partial(self):
        move = self._create_invoice(
            lines=[
                (self.product, 1, 100000, self.tax_5_excl),
                (self.service, 1, 50000, self.tax_exempt),
            ]
        )
        data = move._prepare_edi_document_data()
        taxed, exempt = data["items"]
        self.assertEqual(
            (taxed["precioUnitario"], taxed["baseGravada"], taxed["liquidacionIva"]),
            (105000, 100000, 5000),
        )
        # E737 dBasExe = 0 salvo gravado parcial (Nota Técnica 13)
        self.assertEqual(exempt["baseExenta"], 0)
        self.assertEqual(exempt["totalItem"], 50000)
        self.assertEqual(data["totales"]["totalExento"], 50000)
        self.assertEqual(data["totales"]["totalGravado5"], 105000)
        self.assertEqual(data["totales"]["totalOperacion"], 155000)

    def test_totals_are_sum_of_rounded_items(self):
        move = self._create_invoice(
            lines=[
                (self.product, 1, 1005, self.tax_10),
                (self.product, 1, 1005, self.tax_10),
            ]
        )
        data = move._prepare_edi_document_data()
        self.assertEqual(
            sum(i["baseGravada"] for i in data["items"]),
            data["totales"]["baseGravada10"],
        )
        self.assertEqual(
            sum(i["liquidacionIva"] for i in data["items"]),
            data["totales"]["liquidacionIva10"],
        )
        self.assertEqual(
            sum(i["totalItem"] for i in data["items"]),
            data["totales"]["totalOperacion"],
        )

    def test_zero_quantity_lines_are_skipped(self):
        move = self._create_invoice(
            lines=[
                (self.product, 1, 110000, self.tax_10),
                (self.service, 0, 50000, self.tax_10),
            ]
        )
        self.assertEqual(len(move._prepare_edi_document_data()["items"]), 1)

    def test_credit_terms(self):
        term = self.env["account.payment.term"].create(
            {
                "name": "3 cuotas",
                "line_ids": [
                    (0, 0, {"value": "percent", "value_amount": 33.33, "nb_days": 30}),
                    (0, 0, {"value": "percent", "value_amount": 33.33, "nb_days": 60}),
                    (0, 0, {"value": "percent", "value_amount": 33.34, "nb_days": 90}),
                ],
            }
        )
        move = self._create_invoice(
            lines=[(self.product, 1, 100000, self.tax_10)],
            invoice_payment_term_id=term.id,
        )
        credit = move._prepare_edi_document_data()["condicion"]["credito"]
        self.assertEqual(credit["tipo"], 2)  # cuotas
        amounts = [c["monto"] for c in credit["infoCuotas"]]
        self.assertEqual(sum(amounts), 100000)
        self.assertTrue(all(float(a).is_integer() for a in amounts))
        single = self.env["account.payment.term"].create(
            {
                "name": "30 días",
                "line_ids": [
                    (0, 0, {"value": "percent", "value_amount": 100, "nb_days": 30})
                ],
            }
        )
        move = self._create_invoice(invoice_payment_term_id=single.id)
        self.assertEqual(
            move._prepare_edi_document_data()["condicion"]["credito"]["tipo"], 1
        )


@tagged("post_install", "-at_install", "l10n_py")
class TestReviewNumbering(L10nPyEdiCommon):
    def test_reversal_gets_its_own_number_and_authorization(self):
        nce_auth = self.env["account.authorization"].create(
            {
                "name": "12345678",
                "date_from": date.today() - timedelta(days=30),
                "date_to": date.today() + timedelta(days=335),
                "invoice_number_from": 1,
                "invoice_number_to": 9999999,
                "establishment": "001",
                "expedition_point": "001",
                "l10n_latam_document_type_id": self.doc_type_nce.id,
                "company_id": self.company.id,
            }
        )
        invoice = self._create_invoice()
        self.assertEqual(invoice.l10n_py_invoice_number, 1)
        reversal = invoice._reverse_moves(
            [
                {
                    "invoice_date": date.today(),
                    "l10n_latam_document_type_id": self.doc_type_nce.id,
                }
            ]
        )
        self.assertFalse(reversal.l10n_py_invoice_number)
        self.assertFalse(reversal.l10n_py_authorization_id)
        reversal.action_post()
        self.assertEqual(reversal.l10n_py_authorization_id, nce_auth)
        self.assertEqual(reversal.l10n_py_invoice_number, 1)
        duplicate = invoice.copy()
        self.assertFalse(duplicate.l10n_py_invoice_number)

    def test_journal_authorization_is_default_and_feeds_the_document(self):
        move = self._create_invoice(post=False, l10n_py_authorization_id=False)
        move.action_post()
        self.assertEqual(move.l10n_py_authorization_id, self.authorization)
        other = self.authorization.copy({"expedition_point": "002"})
        move2 = self._create_invoice(l10n_py_authorization_id=other.id)
        data = move2._prepare_edi_document_data()
        self.assertEqual((data["establecimiento"], data["punto"]), ("001", "002"))

    def test_inutilized_ranges_are_skipped(self):
        first = self._create_invoice()
        self.assertEqual(first.l10n_py_invoice_number, 1)
        self.env["l10n_py.number.inutilization"].create(
            {
                "authorization_id": self.authorization.id,
                "number_from": 2,
                "number_to": 4,
                "motive": "Salto de numeración",
                "state": "accepted",
                "company_id": self.company.id,
            }
        )
        self.assertEqual(self._create_invoice().l10n_py_invoice_number, 5)

    def test_partner_mass_write_keeps_each_ruc(self):
        ruc_type = self.env.ref("l10n_py_base.it_ruc")
        partners = self.env["res.partner"].create(
            [
                {
                    "name": "A",
                    "vat": "80009401",
                    "l10n_latam_identification_type_id": ruc_type.id,
                },
                {
                    "name": "B",
                    "vat": "80028061",
                    "l10n_latam_identification_type_id": ruc_type.id,
                },
            ]
        )
        vats = partners.mapped("vat")
        self.assertEqual(len(set(vats)), 2)
        partners.write({"country_id": self.country_py.id})
        self.assertEqual(partners.mapped("vat"), vats)


@tagged("post_install", "-at_install", "l10n_py")
class TestReviewIntegrity(MockConnectorMixin, L10nPyEdiCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_mock_connector()

    # ------------------------------------------------------------- envío
    def test_draft_is_never_transmitted(self):
        sent = []
        self._patch_connector(send_document=lambda c, d: sent.append(d) or self._ok())
        draft = self._create_invoice(post=False)
        with self.assertRaisesRegex(UserError, "Confirme"):
            draft.action_send_edi()
        self.assertEqual(draft._l10n_py_edi_send(), {draft: None})
        self.assertEqual(sent, [])
        self.assertEqual(draft.l10n_py_edi_status, "draft")

    def test_in_flight_document_cannot_go_back_to_draft(self):
        self._patch_connector(
            send_document=lambda c, d: c._make_result(
                "processing", documents=[{"cdc": CDC}]
            )
        )
        move = self._create_invoice()
        move._l10n_py_edi_send()
        self.assertEqual(move.l10n_py_edi_status, "processing")
        with self.assertRaisesRegex(UserError, "todavía no respondió"):
            move.button_draft()

    @mute_logger("odoo.addons.l10n_py_edi_base.models.account_move")
    def test_exception_on_one_document_does_not_affect_the_others(self):
        calls = []

        def send_document(connector, data):
            calls.append(data["numero"])
            if len(calls) == 2:
                raise RuntimeError("boom")
            return self._ok(cdc=CDC if len(calls) == 1 else CDC2)

        self._patch_connector(send_document=send_document)
        self.company.l10n_py_edi_auto_contingency = True
        moves = self._create_invoice() | self._create_invoice() | self._create_invoice()
        results = moves._l10n_py_edi_send()
        self.assertEqual(
            moves.mapped("l10n_py_edi_status"), ["accepted", "error", "accepted"]
        )
        self.assertEqual(moves[0].l10n_py_cdc, CDC)
        self.assertTrue(results[moves[1]]["uncertain"])
        # una excepción tras intentar transmitir es incierta: sin contingencia
        self.assertEqual(moves[1].l10n_py_emission_type, "1")
        self.assertFalse(moves[1].l10n_py_edi_retryable)

    def test_company_without_connector_does_not_block_other_companies(self):
        self._patch_connector(send_document=lambda c, d: self._ok())
        move = self._create_invoice()
        self.connector.unlink()
        self.assertEqual(move._l10n_py_edi_send(), {move: None})
        self.assertEqual(move.l10n_py_edi_status, "error")
        self.assertIn("conector", move.l10n_py_edi_errors)
        self.assertFalse(move.l10n_py_edi_retryable)

    def test_signed_xml_replaces_previous_attempt(self):
        self._patch_connector(
            preview_document=lambda c, d: "<rDE>preview</rDE>",
            send_document=lambda c, d: c._make_result(
                "rejected", documents=[{"cdc": CDC, "xml": "<rDE>v1</rDE>"}]
            ),
        )
        move = self._create_invoice()
        move.action_preview_xml()
        self.assertFalse(
            move.l10n_py_edi_xml,
            "la previsualización no ocupa el campo del XML firmado",
        )
        self._patch_connector(
            send_document=lambda c, d: c._make_result(
                "processing", documents=[{"cdc": CDC, "xml": "<rDE>v2</rDE>"}]
            )
        )
        move._l10n_py_edi_send()
        self.assertEqual(move.l10n_py_edi_xml_attachment_id.raw, b"<rDE>v2</rDE>")
        self._patch_connector(
            send_document=lambda c, d: self._ok(xml="<rDE>v3</rDE>"),
        )
        move.l10n_py_edi_status = "rejected"
        move._l10n_py_edi_send()
        self.assertEqual(move.l10n_py_edi_xml_attachment_id.raw, b"<rDE>v3</rDE>")

    # ------------------------------------------------------------ consulta
    def test_failed_poll_keeps_the_document_pending(self):
        self._patch_connector(
            send_document=lambda c, d: c._make_result(
                "processing", documents=[{"cdc": CDC}]
            )
        )
        move = self._create_invoice()
        move._l10n_py_edi_send()
        self._patch_connector(
            check_status=lambda c, ref: c._error_result(
                "FS-TIMEOUT: sin respuesta", code="FS-TIMEOUT"
            )
        )
        move.action_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "processing")
        self._patch_connector(check_status=lambda c, ref: self._ok())
        move.action_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "accepted")

    def test_batch_result_without_this_document_is_ignored(self):
        self._patch_connector(
            send_document=lambda c, d: c._make_result(
                "processing", documents=[{"cdc": CDC}]
            )
        )
        move = self._create_invoice()
        move._l10n_py_edi_send()
        other_docs = [
            {"cdc": "1" * 44, "status": "rejected"},
            {"cdc": "2" * 44, "status": "accepted"},
        ]
        self._patch_connector(
            check_status=lambda c, ref: c._make_result("rejected", documents=other_docs)
        )
        move.action_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "processing")
        self.assertEqual(move.l10n_py_cdc, CDC)

    # -------------------------------------------------------- cancelación
    def _approved(self):
        self._patch_connector(send_document=lambda c, d: self._ok())
        move = self._create_invoice()
        move._l10n_py_edi_send()
        self.assertEqual(move.l10n_py_edi_status, "accepted")
        return move

    def test_pending_cancellation_follows_the_event_not_the_document(self):
        move = self._approved()
        self._patch_connector(
            cancel_document=lambda c, cdc, reason="": c._make_result("processing")
        )
        event = move.action_cancel_edi("Datos erróneos")
        self.assertEqual((move.l10n_py_edi_status, event.state), ("to_cancel", "sent"))
        # el DE sigue aprobado: la cancelación continúa pendiente
        self._patch_connector(check_status=lambda c, ref: self._ok())
        move.action_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "to_cancel")
        # el proveedor informa que el DE está cancelado
        self._patch_connector(check_status=lambda c, ref: self._ok(cancelled=True))
        move.action_check_edi_status()
        self.assertEqual(
            (move.l10n_py_edi_status, event.state), ("cancelled", "accepted")
        )

    def test_unconfirmed_cancellation_expires(self):
        move = self._approved()
        self._patch_connector(
            cancel_document=lambda c, cdc, reason="": c._make_result("processing")
        )
        event = move.action_cancel_edi("Datos erróneos")
        move.l10n_py_edi_approval_date = fields.Datetime.now() - timedelta(hours=80)
        self._patch_connector(check_status=lambda c, ref: self._ok())
        move.action_check_edi_status()
        self.assertEqual(
            (move.l10n_py_edi_status, event.state), ("accepted", "rejected")
        )
        self.assertIn("no confirmó", move.l10n_py_edi_errors)

    def test_cancel_event_from_menu_is_validated(self):
        move = self._approved()
        other = self._create_invoice()
        Event = self.env["l10n_py.edi.event"]
        self._patch_connector(cancel_document=lambda c, cdc, reason="": self._ok())
        wrong_cdc = Event.create(
            {
                "move_id": move.id,
                "event_type": "cancel",
                "cdc": "9" * 44,
                "reason": "Motivo válido",
            }
        )
        with self.assertRaisesRegex(UserError, "no coincide"):
            wrong_cdc.action_send()
        not_approved = Event.create(
            {
                "move_id": other.id,
                "event_type": "cancel",
                "cdc": CDC,
                "reason": "Motivo válido",
            }
        )
        other.l10n_py_cdc = CDC
        with self.assertRaisesRegex(UserError, "aprobados"):
            not_approved.action_send()
        self.assertEqual(move.l10n_py_edi_status, "accepted")

    # -------------------------------------------------------- contingencia
    def test_auto_contingency_only_when_not_transmitted(self):
        self.company.l10n_py_edi_auto_contingency = True
        self._patch_connector(
            send_document=lambda c, d: c._error_result(
                "sin respuesta", code="DIR-TIMEOUT", retryable=True
            )
        )
        uncertain = self._create_invoice()
        uncertain._l10n_py_edi_send()
        self.assertEqual(
            (uncertain.l10n_py_edi_status, uncertain.l10n_py_emission_type),
            ("error", "1"),
        )
        self._patch_connector(
            send_document=lambda c, d: c._error_result(
                "conexión rechazada", code="DIR-CONN", retryable=True
            )
        )
        safe = self._create_invoice()
        safe._l10n_py_edi_send()
        self.assertEqual(
            (safe.l10n_py_edi_status, safe.l10n_py_emission_type), ("to_send", "2")
        )

    def test_cron_retries_failed_contingency(self):
        self._patch_connector(
            send_document=lambda c, d: c._error_result(
                "conexión rechazada", code="DIR-CONN", retryable=True
            )
        )
        move = self._create_invoice()
        move._l10n_py_switch_to_contingency("Caída de SIFEN")
        self.env["account.move"]._cron_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "error")
        self._patch_connector(send_document=lambda c, d: self._ok())
        self.env["account.move"]._cron_check_edi_status()
        self.assertEqual(move.l10n_py_edi_status, "accepted")

    # ------------------------------------------------------- numeración externa
    def test_provider_number_swaps_with_untransmitted_document(self):
        first = self._create_invoice()
        second = self._create_invoice()
        self.assertEqual(
            (first.l10n_py_invoice_number, second.l10n_py_invoice_number), (1, 2)
        )
        # el proveedor emite el segundo documento con el número 1
        self._patch_connector(
            send_document=lambda c, d: self._ok(number="001-001-0000001")
        )
        second._l10n_py_edi_send()
        self.assertEqual(second.l10n_py_edi_status, "accepted")
        self.assertEqual(
            (first.l10n_py_invoice_number, second.l10n_py_invoice_number), (2, 1)
        )

    # ------------------------------------------------------------- log
    def test_log_is_redacted_and_scoped_to_the_company(self):
        from unittest import mock

        class Response:
            status_code = 200
            content = b'{"ok": true}'
            text = '{"ok": true}'

            @staticmethod
            def json():
                return {"ok": True}

        with mock.patch("requests.request", return_value=Response()):
            self.connector._l10n_py_rest_request(
                "POST",
                "https://api.example.com/send",
                "send",
                "MK",
                data={"recordID": "secreto", "dataJson": "{}"},
                headers={"Authorization": "Bearer x"},
            )
        log = self.env["l10n_py.edi.log"].search(
            [("provider", "=", "mock")], order="id desc", limit=1
        )
        self.assertEqual(log.company_id, self.company)
        self.assertNotIn("secreto", log.request_data)
        self.assertIn("***", log.request_data)

    def test_naive_approval_date_is_paraguay_time(self):
        parsed = self.env["account.move"]._l10n_py_parse_datetime("2026-09-15T10:05:00")
        self.assertEqual(fields.Datetime.to_string(parsed), "2026-09-15 13:05:00")
