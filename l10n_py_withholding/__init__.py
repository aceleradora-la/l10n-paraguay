from . import models
from . import wizards


def post_init_hook(env):
    """Carga los impuestos de retención en las empresas que ya tienen el plan
    de cuentas paraguayo; las nuevas los reciben al cargar el plan."""
    companies = env["res.company"].search(
        [("chart_template", "=", "py"), ("parent_id", "=", False)]
    )
    for company in companies:
        chart_template = env["account.chart.template"].with_company(company)
        data = {
            model: chart_template._parse_csv("py", model, module="l10n_py_withholding")
            for model in ("account.tax.group", "account.tax")
        }
        chart_template._pre_reload_data(company, {}, data)
        chart_template._load_data(data)
