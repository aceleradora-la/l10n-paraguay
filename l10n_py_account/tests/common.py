# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
"""Helpers de test compartidos por los módulos l10n_py."""

from odoo.tests import TransactionCase


def ensure_tax_group(env, company=None):
    """Grupo de impuestos del país fiscal de ``company``.

    Los impuestos toman por defecto un grupo del país fiscal de la compañía.
    Si el plan de cuentas paraguayo no está cargado en ella (la compañía
    principal ya tiene asientos de los datos demo de otros módulos) ese grupo
    no existe: se crea para que los tests no dependan del entorno.
    """
    company = company or env.company
    country = company.account_fiscal_country_id or company.country_id
    group_model = env["account.tax.group"]
    group = group_model.search(
        [("company_id", "=", company.id), ("country_id", "=", country.id)], limit=1
    )
    return group or group_model.create(
        {"name": "IVA (tests)", "company_id": company.id}
    )


def get_supplier_timbrado(env, partner, name, **vals):
    """Timbrado ``name`` del proveedor; se crea la primera vez, sin vencer."""
    timbrado_model = env["l10n_py.supplier.timbrado"]
    partner = partner.commercial_partner_id
    return timbrado_model.search(
        [("name", "=", name), ("partner_id", "=", partner.id)]
    ) or timbrado_model.create(
        {
            "name": name,
            "partner_id": partner.id,
            "medium": "printed",
            "date_to": "2099-12-31",
            **vals,
        }
    )


class OtherCountriesCommon(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_py, cls.company_br = cls.env["res.company"].create(
            [
                {
                    "name": f"Compañía {code}",
                    "country_id": cls.env.ref(f"base.{code}").id,
                    "account_fiscal_country_id": cls.env.ref(f"base.{code}").id,
                }
                for code in ("py", "br")
            ]
        )
