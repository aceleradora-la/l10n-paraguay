# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import logging

from odoo.tools import convert_file

_logger = logging.getLogger(__name__)


def post_init_hook(env):
    """Configura la empresa demo con el plan de cuentas paraguayo.

    En Odoo 17+ el plan de cuentas se instala con ``chart_template.try_loading``,
    que requiere el registro totalmente cargado; por eso NO puede llamarse desde
    los XML de demo (se cargan durante la instalación). Aquí, en el post_init,
    el registro ya está cargado: instalamos el plan en la empresa principal y
    luego cargamos las facturas de demostración, que dependen de él (diarios y
    cuentas por defecto).

    Solo se ejecuta cuando el módulo se instala con datos de demostración.
    """
    # Si el plan se cargó antes de instalar este módulo, la afectación se calculó
    # por el porcentaje (0 % = exento) y el IVA de exportación es exonerado.
    env["account.tax"].browse(
        env["ir.model.data"]
        .search(
            [
                ("model", "=", "account.tax"),
                ("name", "=like", r"%\_py\_tax\_vat\_exonerado\_ventas"),
            ]
        )
        .mapped("res_id")
    ).exists().write({"l10n_py_iva_affectation": "2"})
    module = env["ir.module.module"].search([("name", "=", "l10n_py_account")], limit=1)
    if not module.demo:
        return
    company = env.ref("base.main_company")
    # En post_init el registro aún no está "ready", por lo que try_loading emite
    # un WARNING ("Incorrect usage of try_loading without a fully loaded
    # registry"); la carga funciona igualmente. Silenciamos ese logger solo
    # durante la llamada para no disparar falsos positivos en checklog-odoo.
    chart_logger = logging.getLogger("odoo.addons.account.models.chart_template")
    previous_level = chart_logger.level
    chart_logger.setLevel(logging.ERROR)
    # Si la carga falla por una restricción de la base (el savepoint la
    # deshace) el cursor registra la consulta como ERROR: tampoco es un error
    # de la instalación.
    sql_logger = logging.getLogger("odoo.sql_db")
    previous_sql_level = sql_logger.level
    sql_logger.setLevel(logging.CRITICAL)
    chart_loaded = True
    try:
        # savepoint: si otro módulo con demo (p. ej. point_of_sale) ya generó
        # asientos conciliados, recargar el plan falla al borrarlos. En ese
        # caso se conserva el plan existente y solo se cargan los productos.
        # install_demo=True: en Odoo 19 la carga del plan solo purga la
        # contabilidad demo previa (facturas ya validadas por el demo de
        # `account`) con este flag; sin él, marcar "Usa documentos" en los
        # diarios falla con la constraint de l10n_latam_invoice_document.
        with env.cr.savepoint():
            env["account.chart.template"].try_loading("py", company, install_demo=True)
    except Exception as e:  # noqa: BLE001 - la demo nunca bloquea la instalación
        chart_loaded = False
        _logger.info(
            "l10n_py_account: no se pudo cargar el plan de cuentas paraguayo en "
            "la empresa principal (%s); se omiten las facturas demo",
            e,
        )
    finally:
        chart_logger.setLevel(previous_level)
        sql_logger.setLevel(previous_sql_level)
    if not chart_loaded:
        # los productos demo no dependen del plan (impuestos por búsqueda) y
        # otros módulos (l10n_py_edi_base) los referencian en su demo
        convert_file(
            env,
            "l10n_py_account",
            "demo/product_product_demo.xml",
            {},
            mode="init",
            noupdate=True,
        )
        return
    for fname in (
        "demo/product_product_demo.xml",
        "demo/account_customer_invoice_demo.xml",
        "demo/account_supplier_invoice_demo.xml",
    ):
        _logger.info("l10n_py_account: cargando demo %s", fname)
        convert_file(
            env,
            "l10n_py_account",
            fname,
            {},
            mode="init",
            noupdate=True,
        )
