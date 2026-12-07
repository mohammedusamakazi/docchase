# 0014 · Docker Compose for the office machine, Kubernetes only for hosted mode

- **Status:** accepted
- **Date:** 2026-12-06

## Context
The default target is one Windows or Linux PC in an office with no IT team. Hosted installs for
businesses without hardware need isolation and repeatable operations.

## Decision
`deploy/compose/compose.yaml` runs Postgres, Ollama, the app, the worker, and optionally the simulator
(profile `demo`) and a Cloudflare Tunnel (profile `tunnel`). `deploy/installer/install.sh` and
`install.ps1` check the machine (memory, disk, disk encryption), create `.env` with random secrets and
pull the models. The Helm chart deploys the same image as one release per business with network
policies; CI installs it on kind.

## Consequences
- One artefact, two operating models.
- Two sets of manifests to keep in step; CI exercises both.

## Alternatives considered
- **Kubernetes everywhere:** too much for an office PC.
- **Native Windows services:** no isolation, hard to upgrade.
