PYTHON ?= python3
VENV := backend/.venv
BIN := $(VENV)/bin
BASE_URL ?= http://localhost:8000
DOSSIER_YAML ?= master_experience.yaml
PROVIDER ?= manual_batch

.PHONY: help install lint test migrate migrate-check openapi openapi-check check dev smoke-live smoke-scoring

help:
	@echo "Outwall development targets:"
	@echo "  make install        Create backend/.venv and install package + dev deps"
	@echo "  make lint           Run ruff linter"
	@echo "  make test           Run offline pytest suite"
	@echo "  make migrate-check  Verify Alembic upgrade head on a fresh SQLite DB"
	@echo "  make openapi        Export OpenAPI 3.1 schema to docs/openapi.json"
	@echo "  make openapi-check  Fail if docs/openapi.json differs from generated schema"
	@echo "  make check          Run all CI checks locally (lint, test, migrate-check, openapi-check)"
	@echo "  make dev            Start FastAPI server with reload on port 8000"
	@echo "  make smoke-live     Run optional live smoke test against running server ($(BASE_URL))"
	@echo "  make smoke-scoring  Import $(DOSSIER_YAML), run Apple/NVIDIA/Ciena expedition, score & query green flares"

install:
	@test -d $(VENV) || $(PYTHON) -m venv $(VENV)
	$(BIN)/pip install -e "backend[dev]"

lint:
	$(BIN)/ruff check backend

test:
	$(BIN)/pytest -v backend/tests

migrate:
	$(BIN)/alembic -c backend/alembic.ini upgrade head

migrate-check:
	DATABASE_URL="sqlite+pysqlite:////tmp/outwall_alembic_check.db" $(BIN)/alembic -c backend/alembic.ini upgrade head
	rm -f /tmp/outwall_alembic_check.db

openapi:
	$(BIN)/python -m outwall.export_openapi

openapi-check: openapi
	git diff --exit-code docs/openapi.json

check: lint test migrate-check openapi-check

dev:
	$(BIN)/uvicorn outwall.main:app --reload

smoke-live:
	@echo "-> GET $(BASE_URL)/health"
	curl -sf "$(BASE_URL)/health" && echo ""
	@echo "-> POST $(BASE_URL)/api/v1/companies/check"
	curl -sf -X POST "$(BASE_URL)/api/v1/companies/check" && echo ""
	@echo "-> POST $(BASE_URL)/api/v1/expeditions (apple, max_batch=15)"
	curl -sf -X POST "$(BASE_URL)/api/v1/expeditions" \
		-H "Content-Type: application/json" \
		-d '{"company_ids": ["apple"], "max_batch": 15}' && echo ""
	@echo "-> GET $(BASE_URL)/api/v1/jobs/pending-batch?limit=15"
	curl -sf "$(BASE_URL)/api/v1/jobs/pending-batch?limit=15" && echo ""

smoke-scoring:
	@test -f "$(DOSSIER_YAML)" || (echo "Missing $(DOSSIER_YAML); pass DOSSIER_YAML=/path/to/file.yaml" && exit 1)
	@echo "-> POST $(BASE_URL)/api/v1/dossier/import-yaml"
	$(BIN)/python -c 'import json, pathlib, sys; print(json.dumps({"yaml_content": pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")}))' "$(DOSSIER_YAML)" \
		| curl -sf -X POST "$(BASE_URL)/api/v1/dossier/import-yaml" -H "Content-Type: application/json" -d @- && echo ""
	@echo "-> POST $(BASE_URL)/api/v1/expeditions (apple, nvidia, ciena)"
	EXP_ID=$$($(BIN)/python -c 'import json, urllib.request; req = urllib.request.Request("$(BASE_URL)/api/v1/expeditions", data=json.dumps({"company_ids": ["apple", "nvidia", "ciena"], "max_batch": 15}).encode(), headers={"Content-Type": "application/json"}, method="POST"); print(json.loads(urllib.request.urlopen(req).read())["id"])') && \
	echo "Expedition ID: $$EXP_ID" && \
	curl -sf -X POST "$(BASE_URL)/api/v1/expeditions/$$EXP_ID/score" -H "Content-Type: application/json" -d '{"provider": "$(PROVIDER)", "max_jobs": 15}' && echo "" && \
	echo "-> GET $(BASE_URL)/api/v1/jobs?flare=green" && \
	curl -sf "$(BASE_URL)/api/v1/jobs?flare=green" && echo ""
