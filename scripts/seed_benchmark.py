#!/usr/bin/env python3
"""Load demo users and benchmark master data; with --scenario also post the benchmark transactions.

    python scripts/seed_benchmark.py [--scenario]

Run after `alembic upgrade head`. Needs DATABASE_URL, JWT_SECRET and SEED_DEMO_PASSWORD.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" if (ROOT / "backend").exists() else ROOT))

from app.benchmark import run_scenario, seed_master_data  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scenario", action="store_true", help="also post the benchmark transactions")
    args = parser.parse_args()
    password = os.environ.get("SEED_DEMO_PASSWORD", "")
    if len(password) < 8:
        sys.exit("Set SEED_DEMO_PASSWORD (at least 8 characters) before seeding.")
    with SessionLocal() as db:
        seed_master_data(db, password)
        print("Master data and opening stock are in place.")
        if args.scenario:
            run_scenario(db)
            print("Benchmark scenario posted. Verify with: python scripts/verify_benchmark.py")


if __name__ == "__main__":
    main()
