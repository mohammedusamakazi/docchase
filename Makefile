# Every command a user or CI needs, one per line. Versions come from versions.env.
include versions.env
export

COMPOSE = docker compose --env-file versions.env --env-file .env -f deploy/compose/compose.yaml
DEMO    = docker compose --env-file versions.env --env-file deploy/compose/demo.env -f deploy/compose/compose.yaml --profile demo

.PHONY: help install demo demo-month up down logs lint typecheck test test-db evals evals-office web-test e2e helm-lint tf-validate diagrams

help:            ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

install:         ## Office install (checks the machine, creates .env, pulls models)
	./deploy/installer/install.sh

demo:            ## Full demo with simulated WhatsApp and Tally (small models)
	./deploy/installer/install.sh --demo

demo-month:      ## Play a simulated month against the running demo and check the outcome
	$(DEMO) exec -T simulator python -m simulator.month --app http://app:8000 --sim http://localhost:8090

up:              ## Start the office stack
	$(COMPOSE) up -d
down:            ## Stop (data is kept in Docker volumes)
	$(COMPOSE) down
logs:            ## Follow app and worker logs
	$(COMPOSE) logs -f app worker

lint:            ## Ruff
	ruff check app simulator evals tests && ruff format --check app simulator evals tests
typecheck:       ## mypy
	mypy app
test:            ## Unit tests (no database, no models)
	pytest -m "not db" --cov=app --cov-report=term-missing
test-db:         ## Database tests (needs MUK_DATABASE_URL and `alembic upgrade head`)
	pytest -m db
evals:           ## Evals with the CI models (needs Ollama on MUK_OLLAMA_URL)
	python -m evals.run --profile ci
evals-office:    ## Evals with the office models
	python -m evals.run --profile office

web-test:        ## Web unit tests
	cd web && npm ci && npm test
e2e:             ## Browser tests against the running demo
	cd web && npx playwright test

helm-lint:       ## Lint and render the Helm chart
	helm lint deploy/helm/muk-backoffice && helm template t deploy/helm/muk-backoffice >/dev/null
tf-validate:     ## Validate the Terraform module
	cd deploy/terraform/aws-vm && terraform init -backend=false && terraform validate

diagrams:        ## Render docs/diagrams/*.mmd to SVG
	for f in docs/diagrams/*.mmd; do npx -y @mermaid-js/mermaid-cli@11.17.1 -i $$f -o $${f%.mmd}.svg \
	  -c docs/diagrams/mermaid.config.json -p docs/diagrams/puppeteer.config.json -b transparent; done
