# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""``res.partner.l10n_py_doc_type`` pasó a usar los códigos iTipIDRec del
Manual Técnico SIFEN. Las bases creadas antes de ese cambio guardaban
3 = carnet de residencia y 4 = innominado; ahora son 4 y 5."""

from odoo.tools import parse_version

# Primera versión de cada serie que ya guarda los códigos nuevos. Una base
# que llega desde otra serie ya convertida no se vuelve a convertir.
NEW_CODES_SINCE = {"18.0": "18.0.1.1.0", "19.0": "19.0.1.1.0"}


def migrate(cr, version):
    if not version:
        return
    since = NEW_CODES_SINCE.get(".".join(version.split(".")[:2]))
    if not since or parse_version(version) >= parse_version(since):
        return
    cr.execute(
        "UPDATE res_partner SET l10n_py_doc_type = '5' WHERE l10n_py_doc_type = '4'"
    )
    cr.execute(
        "UPDATE res_partner SET l10n_py_doc_type = '4' WHERE l10n_py_doc_type = '3'"
    )
