"""Tests run against a real PostgreSQL database named by TEST_DATABASE_URL, built by the migrations.

The database is wiped, so the URL must contain 'test'.
"""
import os
import secrets
from decimal import Decimal as D
from functools import lru_cache
from pathlib import Path

import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL", "")
if "test" not in TEST_URL.rsplit("/", 1)[-1]:
    raise RuntimeError("Set TEST_DATABASE_URL to a disposable database whose name contains 'test'")
os.environ["DATABASE_URL"] = TEST_URL
os.environ.setdefault("JWT_SECRET", secrets.token_hex(32))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from app import benchmark  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Customer, Supplier  # noqa: E402
from app.utils.dates import today_ist  # noqa: E402

PASSWORD = "Test@12345"
benchmark.hash_password = lru_cache(maxsize=None)(hash_password)  # one bcrypt hash per run, for speed


@pytest.fixture(scope="session", autouse=True)
def schema():
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    backend = Path(__file__).resolve().parent.parent
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def seeded(schema):
    """Every test starts from freshly seeded master data."""
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    with SessionLocal() as db:
        benchmark.seed_master_data(db, PASSWORD)


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


class Api:
    def __init__(self, username: str):
        self.client = TestClient(app)
        response = self.client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
        assert response.status_code == 200, response.text
        self.token = response.json()["access_token"]
        self.client.cookies.clear()
        self.client.headers["Authorization"] = f"Bearer {self.token}"

    def get(self, url, status=200, **params):
        response = self.client.get(f"/api{url}", params=params)
        assert response.status_code == status, f"GET {url}: {response.status_code} {response.text}"
        return response.json()

    def post(self, url, body=None, status=None):
        response = self.client.post(f"/api{url}", json=body)
        expected = (200, 201) if status is None else (status,)
        assert response.status_code in expected, f"POST {url}: {response.status_code} {response.text}"
        return response.json()


@pytest.fixture
def api():
    cache: dict[str, Api] = {}

    def login(username: str) -> Api:
        if username not in cache:
            cache[username] = Api(username)
        return cache[username]

    return login


@pytest.fixture
def ids(db):
    """Primary keys of seeded records, by short name."""
    found = {code: benchmark.item_id(db, code) for code, *_ in benchmark.ITEMS}
    found.update({c.code: c.id for c in db.scalars(select(Customer))})
    found.update({s.code: s.id for s in db.scalars(select(Supplier))})
    return found


def today() -> str:
    return today_ist().isoformat()


def run_body(ids, **overrides) -> dict:
    """The benchmark production run."""
    used = {"RM-FLOUR": ("40", "0"), "RM-OIL": ("10.5", "0"), "RM-SPICE": ("1.2", "0"),
            "PK-POUCH200": ("188", "6"), "PK-CARTON": ("9", "0")}
    body = {"product_id": ids["FG-MUR200"], "batch_size": "200", "production_date": today(), "good_output": "188",
            "labour_cost": "1200", "utility_cost": "600",
            "consumption": [{"item_id": ids[c], "actual_qty": a, "damaged_qty": d} for c, (a, d) in used.items()]}
    return {**body, **overrides}


def order_body(ids, customer: str, quantity: str, **extra) -> dict:
    return {"customer_id": ids[customer], "lines": [{"product_id": ids["FG-MUR200"], "quantity": quantity}], **extra}


def stock_of(api_client) -> dict[str, D]:
    return {row["code"]: D(row["qty_on_hand"]) for row in api_client.get("/stock")}
