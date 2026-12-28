{
    "name": "Paraguay - Nota de Remisión",
    "version": "19.0.1.0.0",
    "category": "Accounting/Localizations",
    "summary": "Nota de remisión preimpresa o de autoimpresor desde las entregas",
    "author": "KMEE, Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/l10n-paraguay",
    "license": "LGPL-3",
    "countries": ["py"],
    "depends": [
        "l10n_py_account",
        "sale_stock",
    ],
    "data": [
        # Security
        "security/ir.model.access.csv",
        "security/l10n_py_stock_security.xml",
        # Report
        "report/remission_report.xml",
        # Wizards
        "wizards/l10n_py_remission_cancel_views.xml",
        # Views
        "views/l10n_py_vehicle_views.xml",
        "views/l10n_py_remission_views.xml",
        "views/stock_picking_type_views.xml",
        "views/stock_picking_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}
