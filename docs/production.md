# What I'd do in production

This repository is a complete, tested system, but some things a paid deployment needs are deliberately
out of scope or verified only against the simulator. In priority order:

1. **Real-Tally contract tests.** The Tally connector is verified against the simulator only. Record the
   XML exchanges with TallyPrime Release 6/7 on a test company and replay them in CI; add a ledger-name
   mapping screen, since real charts of accounts differ.
2. **Retention and erasure.** Per-type retention (documents, messages, model call records) and
   delete-on-request for a counterparty, with the erasure itself recorded in the audit log.
3. **Backups.** Nightly `pg_dump` plus the document volume, encrypted with a key the business holds,
   to a location it chooses; a restore drill in CI.
4. **Anchor the audit chain.** Send the latest hash to the owner daily (e-mail or WhatsApp) so even a
   database superuser cannot rewrite history unnoticed.
5. **Secrets.** Move `.env` secrets to the OS keychain (office) or a cloud secret manager (own cloud,
   Kubernetes External Secrets). Rotate the WhatsApp token and session secret on a schedule.
6. **Column encryption** for bank statement fields and phone numbers with pgcrypto, keys outside the
   database.
7. **Observability.** OpenTelemetry traces for model calls and jobs, and a daily digest to the owner:
   hours saved, items waiting, errors.
8. **Model bake-off per install.** Run the eval suite on the business's own (consented) documents for two
   or three local model candidates and pick by measured accuracy and speed on that hardware.
9. **WhatsApp operations.** Template approval status checks, phone number quality rating alerts, and
   handling of Meta's rate-limit tiers.
10. **Upgrades.** Signed release images, `install.sh --upgrade` with a pre-upgrade backup and automatic
    rollback if the health check fails.
11. **Load and failure tests.** Month-end volume (thousands of documents in a few days), Ollama restarts,
    Tally offline for a day: the job queue should back off and catch up without duplicates.
12. **Next workflows on the same core:** a purchase checker (supplier bills against purchase orders and
    GSTR-2B) and an order taker (WhatsApp orders into the ledger), each as new action types and
    presets, starting in shadow mode.
