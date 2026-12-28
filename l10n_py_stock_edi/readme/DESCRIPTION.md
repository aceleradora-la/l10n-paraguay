Agrega la modalidad **Electrónica (SIFEN)** a la nota de remisión de las operaciones
de inventario (documento tipo 7 del Manual Técnico v150).

- Firma el documento al emitir, lo transmite con el conector de la empresa e imprime el
  KuDE con CDC y código QR.
- Si SIFEN no responde, el documento ya está firmado: el KuDE sale igual y una tarea
  programada reenvía el mismo XML.
- Una remisión rechazada se corrige y se vuelve a enviar con el mismo número.
- Cancelación por evento, hasta 168 horas después de la aprobación.
- Informa series y lotes, y asocia las facturas electrónicas aprobadas.
- Envío por correo del KuDE y el XML al destinatario.
