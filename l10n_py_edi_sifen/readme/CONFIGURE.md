1. Go to **Settings > Companies** and upload the PKCS12 (.pfx) certificate
   in the "Certificado Digital (SIFEN)" section.

2. Go to **Accounting > Facturación Electrónica > Conectores** and create a
   new connector:
   - Provider: **SIFEN Directo**
   - Environment: **Pruebas** or **Producción**
   - Company: select the company

   - **Enviar por lote** (enabled by default): documents sent together travel
     through the lot service and are resolved by the cron. Disable it to send
     them one by one and get each answer immediately.

3. Click **Probar Conexión** to verify the mTLS connection with SIFEN.
