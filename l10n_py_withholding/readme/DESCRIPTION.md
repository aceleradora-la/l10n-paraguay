Retenciones de impuestos de Paraguay sobre el módulo estándar de retenciones de
Odoo (`l10n_account_withholding_tax`):

- **Impuestos**: IVA (10, 30, 70 y 100% del impuesto), IRE de regímenes especiales,
  INR a no residentes y retenciones sufridas en las cobranzas.
- **Cálculo al pagar**: según la condición de la empresa (designada, exportadora o
  ninguna), la del proveedor y el mínimo mensual de diez jornales.
- **Comprobantes**: uno por factura, con archivo para importarlo en Tesakã y lectura
  del número que asigna la DNIT.

Normas consultadas: Ley 6380/2019, Decreto 3107/2019 (arts. 37, 38, 41 y 44 del
anexo) y su modificación por el Decreto 6738/2022, Decretos 3181/2019 y 3182/2019, y
RG 39/2020. Los porcentajes son datos editables en cada impuesto.

No incluye:

- El IDU (dividendos): su comprobante se emite en Marangatú, no en Tesakã.
- El envío directo a la DNIT: el comprobante con valor fiscal es el que emite Tesakã.
