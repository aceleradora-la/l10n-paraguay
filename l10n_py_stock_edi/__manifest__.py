{
    "name": "Paraguay - Nota de Remisión Electrónica",
    "version": "19.0.1.0.0",
    "category": "Accounting/Localizations",
    "summary": "Nota de remisión electrónica (SIFEN) desde las entregas",
    "author": "KMEE, Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/l10n-paraguay",
    "license": "LGPL-3",
    "countries": ["py"],
    "depends": [
        "l10n_py_stock",
        "l10n_py_edi_base",
    ],
    "data": [
        # Data
        "data/ir_cron_data.xml",
        # Report
        "report/remission_kude.xml",
        # Views
        "views/l10n_py_remission_views.xml",
        "views/l10n_py_edi_event_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": True,
}
