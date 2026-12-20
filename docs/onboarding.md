# Onboarding a business

Target: one working day of setup, then one to two weeks in shadow mode.

| Step | What happens | Command or screen |
|---|---|---|
| 1. Machine check | Memory, disk, Docker, disk encryption | `./deploy/installer/install.sh` (Windows: `install.ps1`) |
| 2. Configure | Fill `.env`: WhatsApp Cloud API number, Tally company, owner phone, preset | `.env` (created with random secrets) |
| 3. Install | Images built, local models downloaded once, database migrated | run the installer again |
| 4. Connect Tally | Enable Tally's XML interface (F1 > Settings > Connectivity, port 9000) | `DOCCHASE_TALLY_URL` |
| 5. WhatsApp | Register the three templates in WhatsApp Manager exactly as in `config/presets/_templates.yaml`; point the webhook to the tunnel URL | Meta app dashboard |
| 6. Import counterparties | From a CSV export: name, ledger name, kind, phone, e-mail, language, opted_in, gstin (a client's GSTIN tells purchase bills from sales invoices) | `python -m app.seed csv counterparties.csv` |
| 7. Measure the manual work | Time how long each task takes by hand; put the minutes in the preset's `minutes_saved` | preset YAML |
| 8. Accuracy check | Run 20–50 of the business's own documents through the review queue; compare local and (if wanted) cloud mode | Review app |
| 9. Shadow mode | The agent records what it would do; staff mark each proposal right, wrong or harmful | Review app → Shadow |
| 10. Go live, step by step | The owner raises one action type at a time; level 2 unlocks only after 200 decisions at 95% agreement | Review app → Autonomy |

## Consent

Only numbers recorded as opted in are ever messaged. `opted_in` must reflect consent the business
actually holds; the CSV import defaults to false. An opt-out reply pauses the case at once and asks
staff to confirm.

## Presets

| Preset | Business | Chases |
|---|---|---|
| `ca-firm` | Accountancy and bookkeeping firm | Monthly client documents, fee payments |
| `distributor` | Wholesale distributor | Supplier tax invoices and challans, customer payments |
| `builder` | Building contractor | Subcontractor RA bills and site receipts, stage payments |

A preset is configuration only: checklists, cadence, limits, ledger names, templates and time per task.
