#!/usr/bin/env python3
"""Single-command end-to-end runner for the DuckLake FinOps Billing Ledger POC."""

from __future__ import annotations

import sys

from ducklake_finops.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["e2e", *sys.argv[1:]]))
