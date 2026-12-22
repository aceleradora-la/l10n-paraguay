Once configured, invoices will be sent directly to SIFEN when clicking
**Enviar a EDI** on the invoice form. The signed XML and KUDE PDF are
stored on the invoice record.

**Lots.** Selecting several invoices and sending them groups them by document
type in lots of up to 50. They stay in *Procesando* until the cron *Verificar
Estado EDI* (or **Consultar estado**) gets the result of each one. SIFEN
recommends waiting at least 10 minutes before querying a lot. Never resend a
document while its lot is being processed: SIFEN temporarily blocks a RUC that
sends duplicates.

**Events.** **Evento SIFEN** on an approved invoice nominates its receiver. Events
on received documents are created from the *Eventos SIFEN* menu with the CDC of
the supplier's document; they are signed with the company certificate.

**SIFEN outage.** SIFEN does not accept the contingency emission type yet
(`iTipEmi = 2` is rejected with code 1050). **Emitir en contingencia** therefore
signs the invoice as a normal emission, produces the KuDE and leaves it in *Para
Enviar* with *Transmisión diferida*; the cron transmits that same XML when SIFEN
is back. The limit is 72 hours from the signature: after that SIFEN approves the
document with an observation, and after 720 hours it rejects it. With
*Contingencia automática* enabled in the company this happens by itself when the
connection cannot be established. A document that was sent without getting an
answer is never deferred: its status is queried first.
