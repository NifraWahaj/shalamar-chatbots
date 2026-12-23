# One place for every check, for both halves of the project. `make help` lists them.
#
#     make install    everything a developer needs, and the commit hooks
#     make check      every fast check: lint, types, the API contract, the tests
#     make e2e        the staff pages in a real browser (slower)
#
# Python runs from the locked environment (uv); the staff pages from frontend/node_modules.

UV  := uv run --frozen
NPM := npm --prefix frontend run --silent

.DEFAULT_GOAL := help
# The chatbots this app is built with, as the image lists them (Dockerfile, CHATBOTS).
APP_CHATBOTS ?= shalamar_paediatrics.bot

.PHONY: help install lint lint-py lint-web types types-py types-web contract test test-py test-web check coverage e2e migration migrate db-status image up down format build clean

help:  ## list the commands
	@grep -hE '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 14

install:  ## the locked Python packages, the staff pages' packages, the commit hooks
	uv sync --frozen
	cd frontend && npm ci
	$(UV) pre-commit install

lint: lint-py lint-web  ## style and likely bugs, without changing anything
lint-py:
	$(UV) ruff check .
	$(UV) ruff format --check .
lint-web:
	$(NPM) lint
	$(NPM) format:check

types: types-py types-web  ## type checks (mypy, TypeScript)
types-py:
	$(UV) mypy
types-web:
	$(NPM) typecheck

contract:  ## the API contract and the front end's generated types are up to date
	CHATBOTS=$(APP_CHATBOTS) $(UV) tools/export_openapi.py --check
	$(NPM) api:check

test: test-py test-web  ## the Python suite and the component tests
test-py:  ## the platform's tests, then each chatbot's (with the coverage floor)
	$(UV) pytest
	CHATBOTS=$(APP_CHATBOTS) $(UV) pytest bots/paediatrics/tests --cov --cov-report=term
test-web:
	$(NPM) test

check: lint types contract test  ## everything above: run before pushing

coverage:  ## the paediatric chatbot's suite (it covers the platform too) with a line-by-line report: htmlcov/index.html
	CHATBOTS=$(APP_CHATBOTS) $(UV) pytest bots/paediatrics/tests --cov --cov-report=term --cov-report=html
	@echo "Open htmlcov/index.html"

e2e:  ## the staff pages end to end, on a throwaway server
	PYTHON=$(CURDIR)/.venv/bin/python $(NPM) e2e

migration:  ## a new platform migration to fill in: make migration m="what changes" (a chatbot's: chain=paediatrics)
	@test -n "$(m)" || (echo 'Say what changes: make migration m="add the child weight column"' && exit 1)
	$(UV) python -c "import shalamar.paediatric_store; from shalamar import migrate; print(migrate.new_revision('$(m)', migrate.chain_named('$(or $(chain),platform)')))"

migrate:  ## bring the database (TRIAGE_DB) up to date now, after a backup; the services also do it on start
	$(UV) python -c "import shalamar.paediatric_store; from shalamar import migrate; [print(c.name, migrate.upgrade(None, c) or 'up to date, or new: no backup needed') for c in migrate.chains()]"

db-status:  ## where the database is in each chain of migrations, and the newest each has
	$(UV) python -c "import shalamar.paediatric_store; from shalamar import migrate; [print(c.name, migrate.current(migrate.default_path(), c), 'newest', migrate.head(c)) for c in migrate.chains()]"

image:  ## the Docker image (docs/installation-guide.md)
	docker build -t shalamar-triage:local .

up:  ## run everything in containers (compose.yaml), settings from .env
	docker compose up -d --build

down:  ## stop the containers (the database volume is kept)
	docker compose down

format:  ## fix formatting and the fixable lint findings
	$(UV) ruff check --fix .
	$(UV) ruff format .
	$(NPM) format

build:  ## the staff pages, for production
	$(NPM) build

clean:  ## remove caches and build output (never data/)
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage frontend/dist frontend/coverage
	find . -name __pycache__ -type d -prune -not -path "./.venv/*" -exec rm -rf {} +
