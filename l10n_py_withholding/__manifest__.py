{
    "name": "Paraguay - Withholding Taxes",
    "version": "19.0.1.0.0",
    "category": "Accounting/Localizations",
    "summary": "Retenciones de IVA, IRE e INR al pagar y comprobantes para Tesakã",
    "author": "KMEE, Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/l10n-paraguay",
    "license": "LGPL-3",
    "countries": ["py"],
    "depends": [
        "l10n_py_account",
        "l10n_account_withholding_tax",
    ],
    "data": [
        # Security
        "security/ir.model.access.csv",
        "security/l10n_py_withholding_security.xml",
        # Data
        "data/l10n_py_daily_wage_data.xml",
        # Report
        "report/withholding_certificate_report.xml",
        # Wizards
        "wizards/account_payment_register_views.xml",
        "wizards/l10n_py_tesaka_import_views.xml",
        # Views
        "views/account_tax_views.xml",
        "views/res_partner_views.xml",
        "views/res_config_settings_views.xml",
        "views/account_move_views.xml",
        "views/l10n_py_daily_wage_views.xml",
        "views/l10n_py_withholding_certificate_views.xml",
        "views/account_payment_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "auto_install": False,
}
