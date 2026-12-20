.PHONY: install test lint format run snapshots clean

VENV := .venv
PYTHON := $(VENV)/bin/python
PYTEST := $(VENV)/bin/pytest
RUFF := $(VENV)/bin/ruff

install:
	uv venv $(VENV) --python 3.13
	uv pip install --python $(PYTHON) -e ".[dev]"

test:
	$(PYTEST)

lint:
	$(RUFF) check .
	$(RUFF) format --check .

format:
	$(RUFF) format .
	$(RUFF) check --fix .

run:
	$(PYTHON) -m ducklake_finops.cli run

snapshots:
	$(PYTHON) -m ducklake_finops.cli snapshot --output-dir docs/images

clean:
	rm -rf .artifacts .pytest_cache .ruff_cache build dist *.egg-info
