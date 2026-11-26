"""Master-data endpoints."""
from decimal import Decimal as D

from conftest import order_body, today


def test_customer_supplier_item_price_and_conversion(api, ids):
    admin = api("admin")
    salesman_id = admin.get("/salesmen")[0]["id"]
    customer = {"code": "C-NEW", "name": "New Shop", "customer_type": "RETAILER", "address": "1 Road",
                "state": "Kerala", "state_code": "32", "salesman_id": salesman_id}
    created = admin.post("/customers", customer, status=201)
    admin.post("/customers", customer, status=409)  # duplicate code
    updated = admin.client.put(f"/api/customers/{created['id']}", json={**customer, "name": "Renamed"})
    assert updated.status_code == 200 and updated.json()["name"] == "Renamed"
    admin.post("/customers", {**customer, "code": "C2", "gstin": "bad"}, status=422)
    admin.post("/customers", {**customer, "code": "C3", "salesman_id": 1}, status=422)  # user 1 is the admin

    supplier = {"code": "S-NEW", "name": "Oil Co", "address": "2 Road", "state": "Tamil Nadu"}
    sid = admin.post("/suppliers", supplier, status=201)["id"]
    assert admin.client.put(f"/api/suppliers/{sid}", json={**supplier, "is_active": False}).status_code == 200
    admin.post("/purchases", {"supplier_id": sid, "supplier_invoice_no": "1", "purchase_date": today(),
                              "lines": [{"item_id": ids["RM-OIL"], "quantity": "1", "rate": "140"}]}, status=422)

    product = admin.post("/items", {"code": "FG-MIX", "name": "Mixture", "item_type": "FINISHED", "base_uom": "PKT",
                                    "hsn_code": "2106", "pack_size": "500 g"}, status=201)
    admin.post("/items", {"code": "FG-BAD", "name": "x", "item_type": "FINISHED", "base_uom": "PKT"}, status=422)
    changed = admin.client.put(f"/api/items/{product['id']}", json={"name": "Mixture 500 g", "reorder_level": "5"})
    assert changed.status_code == 200
    assert admin.client.put(f"/api/items/{product['id']}", json={"name": "x", "reorder_level": "0",
                                                                "qty_on_hand": "99"}).status_code == 422
    admin.post("/unit-conversions", {"item_id": product["id"], "from_uom": "CTN", "to_uom": "PKT", "factor": "12"},
               status=201)
    admin.post("/prices", {"product_id": product["id"], "price": "120", "effective_from": today()}, status=201)
    admin.post("/prices", {"product_id": product["id"], "price": "130", "effective_from": today()}, status=409)
    row = next(p for p in admin.get("/products") if p["code"] == "FG-MIX")
    assert D(row["price"]) == D("120") and D(row["conversions"]["CTN"]) == D("12")


def test_customer_type_price_overrides_general_price(api, ids):
    admin = api("admin")
    admin.post("/prices", {"product_id": ids["FG-MUR200"], "customer_type": "DISTRIBUTOR", "price": "46",
                           "effective_from": today()}, status=201)
    assert D(api("salesman_b").post("/orders", order_body(ids, "CUST-B", "10"))["subtotal"]) == D("460")
    assert D(api("salesman_a").post("/orders", order_body(ids, "CUST-A", "10"))["subtotal"]) == D("500")
