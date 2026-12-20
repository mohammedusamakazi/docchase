# Architecture decision records

| ADR | Decision |
|---|---|
| [0001](0001-single-tenant-self-hosted.md) | Single-tenant, self-hosted by default |
| [0002](0002-local-models-by-default.md) | Local open-weight models by default; Claude opt-in through the business's own cloud |
| [0003](0003-workflow-plus-bounded-agent.md) | Workflow plus a bounded agent instead of a fully autonomous agent |
| [0004](0004-code-enforced-policy-engine.md) | Code-enforced policy engine; the model only proposes typed actions |
| [0005](0005-autonomy-per-action-type.md) | Autonomy per action type, promoted by shadow-mode evidence |
| [0006](0006-confidence-from-evidence.md) | Confidence from validators and route agreement, not model self-score |
| [0007](0007-plain-python-orchestration.md) | Plain Python orchestration instead of an agent framework |
| [0008](0008-postgres-for-everything.md) | PostgreSQL for state, audit log and job queue |
| [0009](0009-hash-chained-audit-log.md) | Hash-chained append-only audit log |
| [0010](0010-template-first-messaging.md) | Template-first outbound messaging; free text only with approval |
| [0011](0011-synthetic-data-only.md) | Synthetic data only; document generator with degradation for evals |
| [0012](0012-simulator-channel.md) | Simulator for demos and CI instead of a live WhatsApp number |
| [0013](0013-tally-xml-interface.md) | Tally integration through its local XML interface |
| [0014](0014-compose-for-office-helm-for-hosted.md) | Docker Compose for the office machine, Kubernetes only for hosted mode |
| [0015](0015-react-pwa.md) | React PWA instead of native mobile apps |
