Direct SIFEN (Sistema Integrado de Facturación Electrónica Nacional) connector
for Paraguay electronic invoicing.

This module extends the generic EDI connector from `l10n_py_edi_base` to provide
direct transmission to SIFEN using the `pysifen` library, without intermediary
services like FactPy or FacturaSend.

Features:

- Direct SOAP/mTLS communication with SIFEN
- Digital signature via PKCS12 certificate
- RDe (Documento Electrónico) building from invoice data
- Support for FE, NCE, NDE, NRE, AFE document types
- Batch sending (`siRecepLoteDE`): up to 50 documents of the same type per
  lot, with the result polled per document
- Signed events: cancellation, number inutilization, receiver nomination and
  the four receiver events (receipt notice, conformity, disconformity,
  unknown document)
- Deferred transmission while SIFEN is down: the document is signed and its
  KuDE can be handed over; the same signed XML is transmitted later
- Status query by CDC or lot, and RUC query
- Test and Production environment support
