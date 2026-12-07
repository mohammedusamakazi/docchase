# Privacy and data handling

Informational, not legal advice. The business is the data fiduciary; the software is built to support
its duties under India's DPDP Act 2023 and WhatsApp Business policy.

| Topic | How it works |
|---|---|
| Where data lives | The business's own machine (default) or its own cloud account. One install per business. |
| Model calls | Local (Ollama) by default. Nothing is sent to an AI service unless the owner sets `DOCCHASE_CLOUD_ENABLED=true`. |
| When the cloud route is on | Only for items the local model left uncertain. Prompt text is masked first (PAN, Aadhaar, phone, bank account, IFSC, e-mail; personal names when Presidio is installed, as in the image). **Images are sent as they are**, which is why the route is opt-in. Daily and monthly spend caps apply. Calls go through the business's own Anthropic, AWS Bedrock or Google Vertex account. |
| Logs and audit | Personal data is masked before it is written. GSTINs, invoice numbers and amounts are kept: they are needed to match records. |
| Access | Sign-in with owner and staff roles; sessions expire after 12 hours; every action is attributed in the audit log. |
| Disk | The installer warns if full-disk encryption (BitLocker, FileVault, LUKS) is off. Documents are stored on that disk. |
| Network | No inbound ports: WhatsApp reaches the webhook through a Cloudflare Tunnel; webhooks are verified with the app secret (HMAC SHA-256). |
| Consent | Messages go only to numbers recorded as opted in; opt-out is honoured at once. |
| Ledger | The agent never edits or deletes posted entries; corrections are new entries made by people. |

## Not yet built

Configurable retention and delete-on-request for a counterparty, column-level encryption for sensitive
fields, and encrypted backups to a location the business chooses. These are listed in
[production](production.md).
