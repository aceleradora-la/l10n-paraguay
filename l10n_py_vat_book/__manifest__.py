{
    "name": "Paraguay - Libros de IVA y RG 90",
    "version": "19.0.1.1.0",
    "category": "Accounting/Localizations/Reporting",
    "summary": "Libros de ventas y compras, y archivo de importación de la RG 90/2021",
    "author": "Aceleradora, Odoo Community Association (OCA)",
    "website": "https://github.com/OCA/l10n-paraguay",
    "license": "LGPL-3",
    "depends": [
        "l10n_py_account",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/l10n_latam_document_type_data.xml",
        "views/account_authorization_views.xml",
        "views/account_move_views.xml",
        "views/res_company_views.xml",
        "views/res_partner_views.xml",
        "wizard/l10n_py_vat_book_wizard_views.xml",
    ],
    "external_dependencies": {
        "python": [
            "xlsxwriter",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}
