# 0001 · Single-tenant, self-hosted by default

- **Status:** accepted
- **Date:** 2026-12-06

## Context
Firms that spend the most time chasing documents and payments (accountants, distributors, contractors)
hold their clients' bank statements, invoices and tax identifiers. They are reluctant to send that data
to a shared SaaS, and a shared database would make one firm's breach every firm's breach.

## Decision
One install serves one business. There is no tenant column anywhere (`app/models.py`); isolation comes
from separate machines, databases and keys. The default target is the business's own PC or mini-server
running Docker Compose. The same images run on a VM in the business's own cloud account
(`deploy/terraform/aws-vm`) or, for hosted mode, one Helm release per business (`deploy/helm`).

## Consequences
- Strongest privacy story and the simplest data model.
- Upgrades are per install, so they must be one command (`make install` re-runs safely) and migrations
  must run automatically on start (`alembic upgrade head` in the image command).
- No cross-customer learning: corrections improve only that business's results.

## Alternatives considered
- **Multi-tenant SaaS:** cheaper to run, but it is exactly what these firms do not want, and it raises the
  stakes of every bug in tenant filtering.
