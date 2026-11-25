"""Real parallel transactions against PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D
from threading import Barrier

from app.benchmark import user
from app.core.database import SessionLocal
from app.core.errors import BusinessError
from app.services import dispatching, invoicing, orders, payments, stock
from app.utils.dates import today_ist


def race(*actions):
    """Run each action in its own session at the same moment; returns 'ok' or the error for each."""
    barrier = Barrier(len(actions))

    def attempt(action):
        with SessionLocal() as db:
            actor = user(db, "admin")
            barrier.wait(timeout=10)
            try:
                action(db, actor)
                db.commit()
                return "ok"
            except BusinessError as error:
                db.rollback()
                return error.message

    with ThreadPoolExecutor(len(actions)) as pool:
        return list(pool.map(attempt, actions))


def make_order(ids, quantity: str, approve: bool = False) -> int:
    with SessionLocal() as db:
        order = orders.create_order(db, user=user(db, "admin"), customer_id=ids["CUST-A"],
                                    lines=[{"product_id": ids["FG-MUR200"], "quantity": D(quantity)}])
        if approve:
            orders.approve_order(db, user=user(db, "admin"), order_id=order.id)
        db.commit()
        return order.id


def approve(order_id):
    return lambda db, actor: orders.approve_order(db, user=actor, order_id=order_id)


def test_simultaneous_approvals_cannot_oversell(ids):
    for _ in range(5):  # repeat: a race that only sometimes fails is still a failure
        first, second = make_order(ids, "30"), make_order(ids, "30")  # 50 in stock
        results = race(approve(first), approve(second))
        assert results.count("ok") == 1, results
        assert any("Insufficient stock" in r for r in results)
        with SessionLocal() as db:
            winner = first if results[0] == "ok" else second
            assert orders.reserved_quantity(db, ids["FG-MUR200"]) == D("30")
            orders.reject_order(db, user=user(db, "admin"), order_id=winner, reason="reset")
            db.commit()


def test_simultaneous_dispatches_deduct_once(ids, db):
    order_id = make_order(ids, "20", approve=True)
    invoice = invoicing.create_invoice(db, user=user(db, "admin"), order_id=order_id)
    db.commit()

    def send(session, actor):
        dispatching.post_dispatch(session, user=actor, invoice_id=invoice.id, dispatch_date=today_ist())

    results = race(send, send, send)
    assert results.count("ok") == 1, results
    assert stock.reconcile(db) == []
    from app.models import Item
    assert db.get(Item, ids["FG-MUR200"], populate_existing=True).qty_on_hand == D("30")


def test_invoice_numbers_stay_unique_and_gap_free(ids, db):
    order_ids = [make_order(ids, "5", approve=True) for _ in range(4)]
    results = race(*[lambda s, a, o=o: invoicing.create_invoice(s, user=a, order_id=o) for o in order_ids])
    assert results == ["ok"] * 4
    from sqlalchemy import select
    from app.models import Invoice
    numbers = sorted(int(n.rsplit("/", 1)[1]) for n in db.scalars(select(Invoice.invoice_number)))
    assert numbers == [1, 2, 3, 4]


def test_simultaneous_payments_cannot_exceed_outstanding(ids, db):
    order_id = make_order(ids, "20", approve=True)
    invoicing.create_invoice(db, user=user(db, "admin"), order_id=order_id)
    db.commit()

    def pay(session, actor):
        payments.record_payment(session, user=actor, customer_id=ids["CUST-A"], amount=D("1000"),
                                payment_date=today_ist(), mode="CASH")

    results = race(pay, pay)  # invoice total is 1050
    assert results.count("ok") == 1, results
