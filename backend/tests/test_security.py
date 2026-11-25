from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.security import create_token
from app.main import app
from app.models import AuditLog, User
from conftest import PASSWORD, order_body, run_body, today

anonymous = TestClient(app)


def test_invalid_login_is_rejected_and_audited(db):
    for username, password in (("admin", "wrong"), ("nobody", PASSWORD)):
        response = anonymous.post("/api/auth/login", json={"username": username, "password": password})
        assert response.status_code == 401 and response.json()["detail"] == "Invalid username or password"
    assert db.scalar(select(func.count()).where(AuditLog.action == "LOGIN_FAILED")) == 2


def test_passwords_are_hashed(db):
    assert all(u.password_hash.startswith("$2b$") and PASSWORD not in u.password_hash
               for u in db.scalars(select(User)))


def test_login_cookie_is_http_only():
    response = TestClient(app).post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_expired_tampered_and_unsigned_tokens(api, db):
    admin_id = db.scalar(select(User.id).where(User.username == "admin"))
    expired = create_token(admin_id, timedelta(seconds=-5))
    forged = jwt.encode({"sub": str(admin_id), "exp": 9999999999}, "a" * 40, algorithm="HS256")
    unsigned = jwt.encode({"sub": str(admin_id), "exp": 9999999999}, None, algorithm="none")
    for token in (expired, forged, unsigned, "garbage"):
        response = anonymous.get("/api/orders", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401, token
    assert "expired" in anonymous.get("/api/orders", headers={"Authorization": f"Bearer {expired}"}).json()["detail"]


def test_deactivated_user_loses_access(api, db):
    client = api("admin")
    db.scalar(select(User).where(User.username == "admin")).is_active = False
    db.commit()
    client.get("/orders", status=401)


def protected_operations():
    public = {"/api/auth/login", "/api/auth/logout", "/api/health"}
    for path, operations in app.openapi()["paths"].items():
        if path in public:
            continue
        for method in operations:
            url = path
            for name in ("order_id", "invoice_id", "customer_id", "supplier_id", "item_id", "run_id",
                         "purchase_id"):
                url = url.replace("{%s}" % name, "1")
            yield method.upper(), url.replace("{key}", "sales-register")


def test_every_endpoint_requires_authentication():
    for method, url in protected_operations():
        assert anonymous.request(method, url).status_code == 401, f"{method} {url}"


@pytest.mark.parametrize("username", ["auditor", "owner"])
def test_read_only_roles_cannot_modify_anything(api, username):
    client = api(username).client
    writes = [(m, u) for m, u in protected_operations() if m != "GET"]
    assert len(writes) > 20
    for method, url in writes:
        assert client.request(method, url, json={}).status_code == 403, f"{method} {url}"


def test_salesman_cannot_perform_admin_or_stock_operations(api, ids):
    salesman = api("salesman_a")
    order = salesman.post("/orders", order_body(ids, "CUST-A", "1"))
    for url, body in ((f"/orders/{order['id']}/approve", None), (f"/orders/{order['id']}/invoice", None),
                      ("/stock/adjustments", {"item_id": ids["RM-OIL"], "kind": "ADJUSTMENT", "quantity": "1",
                                              "reason": "x"}),
                      ("/production-runs", run_body(ids)),
                      ("/payments", {"customer_id": ids["CUST-A"], "amount": "1", "payment_date": today(),
                                     "mode": "CASH"})):
        salesman.post(url, body, status=403)
    for url in ("/stock", "/invoices", "/audit-logs", "/reports/sales-register", "/production-runs"):
        salesman.get(url, status=403)


def test_salesmen_are_isolated_from_each_other(api, ids):
    a, b = api("salesman_a"), api("salesman_b")
    order = a.post("/orders", order_body(ids, "CUST-A", "1", submit=False))
    b.get(f"/orders/{order['id']}", status=403)
    b.post(f"/orders/{order['id']}/submit", status=403)
    b.post("/orders", order_body(ids, "CUST-A", "1"), status=403)  # not B's customer
    assert b.get("/orders") == []
    assert [c["name"] for c in b.get("/customers")] == ["Distributor B"]


def test_salesman_cannot_set_own_price(api, ids):
    body = {"customer_id": ids["CUST-A"], "lines": [{"product_id": ids["FG-MUR200"], "quantity": "1", "rate": "1"}]}
    api("salesman_a").post("/orders", body, status=409)


def test_production_user_cannot_delete_or_cancel_invoices(api, ids):
    admin = api("admin")
    order = api("salesman_a").post("/orders", order_body(ids, "CUST-A", "1"))
    admin.post(f"/orders/{order['id']}/approve")
    invoice = admin.post(f"/orders/{order['id']}/invoice")
    supervisor = api("production")
    assert supervisor.client.delete(f"/api/invoices/{invoice['id']}").status_code == 403
    supervisor.post(f"/invoices/{invoice['id']}/cancel", {"reason": "x"}, status=403)
    assert admin.client.delete(f"/api/invoices/{invoice['id']}").status_code == 409  # not even the admin
    assert admin.get(f"/invoices/{invoice['id']}")["status"] == "POSTED"


def test_posted_invoice_is_protected_in_the_database(api, ids, db):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    admin = api("admin")
    order = api("salesman_a").post("/orders", order_body(ids, "CUST-A", "1"))
    admin.post(f"/orders/{order['id']}/approve")
    admin.post(f"/orders/{order['id']}/invoice")
    for statement in ("DELETE FROM invoices", "UPDATE invoices SET total_amount = 0, taxable_amount = 0, "
                      "cgst_amount = 0, sgst_amount = 0", "UPDATE invoice_items SET quantity = 2"):
        with pytest.raises(DBAPIError):
            db.execute(text(statement))
        db.rollback()


@pytest.mark.parametrize("payload", ["' OR '1'='1", "admin'--", "1; DROP TABLE users; --"])
def test_sql_injection_is_treated_as_data(api, db, payload):
    response = anonymous.post("/api/auth/login", json={"username": payload, "password": payload})
    assert response.status_code == 401
    admin = api("admin")
    assert admin.client.get("/api/orders", params={"status": payload}).json() == []
    assert admin.client.get("/api/stock/movements", params={"item_id": payload}).status_code == 422
    assert admin.client.get("/api/audit-logs", params={"action": payload}).json() == []
    assert db.scalar(select(func.count()).select_from(User)) == 6


@pytest.mark.parametrize("quantity", ["0", "-5", "abc", "1.00001", "999999999999999", "NaN", "Infinity"])
def test_invalid_quantities_are_rejected(api, ids, quantity):
    api("salesman_a").post("/orders", order_body(ids, "CUST-A", quantity), status=422)


def test_unknown_fields_and_future_dates_are_rejected(api, ids):
    api("salesman_a").post("/orders", order_body(ids, "CUST-A", "1", status="APPROVED"), status=422)
    api("production").post("/production-runs", run_body(ids, production_date="2999-01-01"), status=422)
    api("production").post("/production-runs", run_body(ids, labour_cost="-1"), status=422)
