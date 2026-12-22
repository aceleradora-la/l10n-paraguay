1. Cargue la factura del proveedor con su timbrado. Si la operación es distinta de la
   habitual, cambie ahí la operación o el concepto de renta.
2. Al registrar el pago, Odoo propone las retenciones y muestra el neto a pagar. Los
   pagos parciales retienen en proporción y se registran factura por factura.
3. Al confirmar el pago se crea un comprobante por factura en *Contabilidad >
   Proveedores > Comprobantes de retención (PY)*.
4. Selecciónelos y use *Exportar para Tesakã*. Importe el archivo en Tesakã y emita.
5. Exporte desde Tesakã los comprobantes enviados y súbalos con *Leer números de
   Tesakã*. También puede cargar el número a mano.

Un pago con comprobantes emitidos no se puede volver a borrador: primero hay que
anularlos en Tesakã y marcarlos como anulados en Odoo.

**No residentes**: la factura se carga con el IVA de compras, que se retiene por
completo. Si la empresa asume el INR, agregue a la factura una línea con el impuesto
asumido, porque la base incluye ese importe.

**Límites de Tesakã**: su especificación de importación no admite los porcentajes 7,5
y 10,5 de renta, ni el 10% de IVA en operaciones con tasa del 10%. Esos comprobantes se
cargan a mano en Tesakã. Las monedas que no son PYG, USD, EUR o BRL se informan en
guaraníes.
