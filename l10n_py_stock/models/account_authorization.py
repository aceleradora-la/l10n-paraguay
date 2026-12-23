# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models
from odoo.exceptions import ValidationError


class AccountAuthorization(models.Model):
    _inherit = "account.authorization"

    def _compute_next_number(self):
        res = super()._compute_next_number()
        Remission = self.env["l10n_py.remission"]
        for record in self:
            last = Remission._last_used_number(record)
            record.next_number = max(record.next_number, last + 1)
        return res

    def _compute_used_numbers(self):
        res = super()._compute_used_numbers()
        for record in self:
            remissions = (
                self.env["l10n_py.remission"]
                .sudo()
                .search(
                    [("authorization_id", "=", record.id), ("number_first", ">", 0)]
                )
            )
            record.used_numbers += sum(
                remission.number_last - remission.number_first + 1
                for remission in remissions
            )
        return res

    def check_number_available(self, number, exclude_move_id=False):
        res = super().check_number_available(number, exclude_move_id=exclude_move_id)
        used = (
            self.env["l10n_py.remission"]
            .sudo()
            .search(
                [
                    ("authorization_id", "=", self.id),
                    ("number_first", ">", 0),
                    ("number_first", "<=", number),
                    ("number_last", ">=", number),
                ],
                limit=1,
            )
        )
        if used:
            raise ValidationError(
                self.env._(
                    "El número %(number)s ya fue utilizado en la nota de remisión "
                    "%(remission)s.",
                    number=number,
                    remission=used.display_name,
                )
            )
        return res
