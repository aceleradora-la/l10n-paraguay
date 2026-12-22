Libros de IVA y registro mensual de comprobantes (RG 90/2021) para Paraguay.

- **Libros de ventas y compras** en Excel, con las columnas del modelo que publica la
  DNIT, importes en guaraníes y totales. Incluye los comprobantes electrónicos y los
  propios anulados.
- **Archivo de importación de la RG 90** para la obligación 955, según la Especificación
  Técnica para Importación, versión 1 (06/2021): TXT o CSV en UTF-8, comprimido en ZIP y
  con el nombre `RUC_REG_MMAAAA_XXXXX`. Si hay más de 5.000 comprobantes, genera varios
  archivos.
- **Control previo**: si a un comprobante le faltan datos que Marangatu exige, no genera
  el archivo y lista qué corregir.
- **Tipos de comprobante de compra** que faltaban: despacho de importación, ticket,
  boleta de venta, boleta resimple, boletos y entradas.

Las notas de crédito recibidas van en Ventas y las emitidas en Compras, como indica la
guía de registro manual de Marangatu.
