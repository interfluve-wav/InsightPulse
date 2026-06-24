PYTHON ?= python3
PIP ?= pip3
PORT ?= 8000

.PHONY: help install install-dev install-stripe install-pandas test lint format typecheck doctor run run-dry run-live serve clean docker-build docker-run docker-shell

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## Install the package + runtime deps
	$(PIP) install -e .

install-dev: ## Install with dev tools (pytest, ruff, mypy)
	$(PIP) install -e ".[dev]"

install-stripe: ## Install optional Stripe SDK
	$(PIP) install -e ".[stripe]"

install-pandas: ## Install optional pandas (only needed for --score-leads)
	$(PIP) install -e ".[pandas]"

test: ## Run the test suite
	$(PYTHON) -m pytest tests/

lint: ## Run ruff linter
	ruff check insightpulse/ tests/

format: ## Run ruff formatter
	ruff format insightpulse/ tests/

typecheck: ## Run mypy
	$(PYTHON) -m mypy insightpulse/

doctor: ## Validate env + API keys
	$(PYTHON) -m insightpulse doctor

run: ## Run the full live pipeline
	$(PYTHON) -m insightpulse

run-dry: ## Aggregate + synthesize only (no email, no Notion log)
	$(PYTHON) -m insightpulse run --dry-run

run-live: ## Full live pipeline with [TEST] markers
	$(PYTHON) -m insightpulse run --live-test

serve: ## Start the API server on PORT (default 8000)
	uvicorn insightpulse.api:app --host 0.0.0.0 --port $(PORT) --reload

clean: ## Remove build artifacts
	rm -rf build/ dist/ *.egg-info .ruff_cache .mypy_cache .pytest_cache
	find . -type d -name __pycache__ -exec rm -rf {} +

docker-build: ## Build the Docker image
	docker build -t insightpulse:dev .

docker-run: ## Run the Docker image (mounts .env + state)
	docker run --rm -p $(PORT):8000 \
		-v $(PWD)/.env:/app/.env:ro \
		-v insightpulse-data:/data \
		insightpulse:dev

docker-shell: ## Open a shell in the Docker image
	docker run --rm -it \
		-v $(PWD)/.env:/app/.env:ro \
		-v insightpulse-data:/data \
		--entrypoint /bin/bash \
		insightpulse:dev
