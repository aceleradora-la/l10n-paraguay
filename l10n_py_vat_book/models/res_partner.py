# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models

ID_TYPES = [
    ("11", "RUC"),
    ("12", "Cédula de Identidad"),
    ("13", "Pasaporte"),
    ("14", "Cédula Extranjero"),
    ("15", "Sin Nombre"),
    ("16", "Diplomático"),
    ("17", "Identificación Tributaria"),
]
# Tipo de documento SIFEN (D024) -> tabla 3 de la RG 90. El carnet de
# residencia (4) y "Otro" (9) no tienen equivalente: se eligen a mano.
SIFEN_TO_RG90 = {"1": "12", "2": "13", "3": "14", "5": "15", "6": "16"}


class ResPartner(models.Model):
    _inherit = "res.partner"

    l10n_py_rg90_id_type = fields.Selection(
        ID_TYPES,
        string="Tipo de Identificación RG 90",
        help="Completar solo si el tipo de identificación del contacto no tiene "
        "un equivalente en el registro de comprobantes. Vacío: se deduce.",
    )

    def _l10n_py_rg90_identification(self):
        """``(tipo, número)`` según la tabla 3; ``False`` en lo que falte."""
        self.ensure_one()
        forced = self.l10n_py_rg90_id_type
        if self.l10n_py_ruc and forced in (False, "11"):
            return "11", self.l10n_py_ruc
        number = self.l10n_py_doc_number or self.vat
        if forced:
            return forced, number
        id_type = self.l10n_latam_identification_type_id
        doc_type = self.l10n_py_doc_type or self._get_identification_doc_type_map().get(
            id_type.id
        )
        if doc_type:
            return SIFEN_TO_RG90.get(doc_type, False), number
        if id_type == self.env.ref("l10n_latam_base.it_pass", raise_if_not_found=False):
            return "13", number
        if id_type.is_vat and number and self.country_id.code not in (False, "PY"):
            return "17", number
        return False, number
