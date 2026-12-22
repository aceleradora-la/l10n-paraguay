# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import base64
import json

from odoo import fields, models
from odoo.exceptions import UserError


class L10nPyTesakaImport(models.TransientModel):
    _name = "l10n_py.tesaka.import"
    _description = "Leer números de comprobantes emitidos en Tesakã"

    file = fields.Binary(string="Archivo exportado de Tesakã", required=True)
    filename = fields.Char()
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company
    )

    def action_import(self):
        """Completa número y control con el archivo de exportación de Tesakã
        (bloques ``datos`` y ``recepcion`` de su especificación técnica)."""
        self.ensure_one()
        try:
            records = json.loads(base64.b64decode(self.file).decode("utf-8-sig"))
            issued = [
                (record["datos"], record["recepcion"])
                for record in records
                if (record.get("recepcion") or {}).get("procesamientoCorrecto")
                and record["recepcion"].get("numeroComprobante")
            ]
            keys = [
                (
                    data["informado"].get("ruc")
                    or data["informado"].get("identificacion"),
                    data["transaccion"]["numeroComprobanteVenta"],
                    data["retencion"]["fecha"],
                    float(data["retencion"]["retencionTotal"]),
                )
                for data, _reception in issued
            ]
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise UserError(
                self.env._("El archivo no tiene el formato de exportación de Tesakã.")
            ) from error
        pending = self.env["l10n_py.withholding.certificate"].search(
            [
                ("company_id", "=", self.company_id.id),
                ("state", "in", ("draft", "exported")),
            ]
        )
        updated = self.env["l10n_py.withholding.certificate"]
        unmatched = []
        for (partner_id, invoice, date, total), (_data, reception) in zip(
            keys, issued, strict=True
        ):
            number = reception["numeroComprobante"]
            if self.env["l10n_py.withholding.certificate"].search_count(
                [
                    ("company_id", "=", self.company_id.id),
                    ("number", "=", number),
                ],
                limit=1,
            ):
                continue
            match = (pending - updated).filtered(
                lambda c, p=partner_id, i=invoice, d=date, t=total: (
                    c._l10n_py_matches_tesaka(p, i, d, t)
                )
            )
            if len(match) != 1:
                unmatched.append(number)
                continue
            match._l10n_py_set_issued(number, reception.get("numeroControl"))
            updated |= match
        message = self.env._(
            "Comprobantes actualizados: %(count)s.", count=len(updated)
        )
        if unmatched:
            message += " " + self.env._(
                "Sin correspondencia en Odoo: %(numbers)s.",
                numbers=", ".join(unmatched),
            )
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "message": message,
                "type": "warning" if unmatched else "success",
                "sticky": bool(unmatched),
                "next": {"type": "ir.actions.act_window_close"},
            },
        }
