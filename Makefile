.PHONY: setup install lint typecheck test run benchmark deep-experiments all health maintain verify snapshots clean

VENV := .venv
PYTHON := $(VENV)/bin/python
PYTEST := $(VENV)/bin/pytest
RUFF := $(VENV)/bin/ruff
MYPY := $(VENV)/bin/mypy

setup: install

install:
	uv venv $(VENV) --python 3.13
	uv pip install --python $(PYTHON) -e ".[dev]"

lint:
	$(RUFF) check .
	$(RUFF) format --check .

typecheck:
	$(MYPY) --strict src tests

test:
	$(PYTEST) -v --cov=ducklake_finops --cov-report=term-missing

run:
	$(PYTHON) -m ducklake_finops.cli run

benchmark:
	$(PYTHON) -m ducklake_finops.cli benchmark
	$(PYTHON) -m ducklake_finops.cli scale-benchmark --tiers 5000,25000,50000 --batches 50

deep-experiments:
	$(PYTHON) -m ducklake_finops.cli scale-benchmark --tiers 5000,25000,50000 --batches 50

all:
	$(PYTHON) scripts/run_all.py

health:
	$(PYTHON) -m ducklake_finops.cli health

maintain:
	$(PYTHON) -m ducklake_finops.cli maintain

verify: lint typecheck test

snapshots:
	$(PYTHON) -m ducklake_finops.cli snapshot --output-dir docs/images

clean:
	rm -rf .artifacts .pytest_cache .ruff_cache .mypy_cache .coverage build dist *.egg-info
