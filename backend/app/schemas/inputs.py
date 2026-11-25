"""Request bodies. Unknown fields are rejected and numbers are bounded Decimals."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Quantity = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=4)]
QuantityOrZero = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)]
Amount = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
AmountOrZero = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")]
Uom = Annotated[str, StringConstraints(min_length=1, max_length=5)]
RequestId = Annotated[str, StringConstraints(min_length=8, max_length=64)]
Gstin = Annotated[str, StringConstraints(pattern=r"^[0-9]{2}[A-Z0-9]{13}$")]


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(In):
    username: Annotated[str, StringConstraints(min_length=1, max_length=50)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=72)]


class CustomerIn(In):
    code: Code
    name: Text
    customer_type: Literal["RETAILER", "DISTRIBUTOR"]
    address: LongText
    state: Text
    state_code: Annotated[str, StringConstraints(pattern=r"^[0-9]{2}$")]
    gstin: Gstin | None = None
    phone: Annotated[str, StringConstraints(max_length=20)] | None = None
    payment_terms_days: Annotated[int, Field(ge=0, le=365)] = 30
    salesman_id: int | None = None
    is_active: bool = True


class SupplierIn(In):
    code: Code
    name: Text
    address: LongText
    state: Text
    gstin: Gstin | None = None
    phone: Annotated[str, StringConstraints(max_length=20)] | None = None
    is_active: bool = True


class ItemIn(In):
    code: Code
    name: Text
    item_type: Literal["RAW", "PACKAGING", "FINISHED"]
    base_uom: Uom
    reorder_level: QuantityOrZero = Decimal("0")
    hsn_code: Annotated[str, StringConstraints(pattern=r"^[0-9]{4,8}$")] | None = None
    pack_size: Annotated[str, StringConstraints(max_length=30)] | None = None


class ItemUpdate(In):
    name: Text
    reorder_level: QuantityOrZero
    is_active: bool = True


class PriceIn(In):
    product_id: int
    customer_type: Literal["RETAILER", "DISTRIBUTOR"] | None = None
    price: Amount
    effective_from: date


class ConversionIn(In):
    item_id: int | None = None
    from_uom: Uom
    to_uom: Uom
    factor: Quantity


class AdjustmentIn(In):
    item_id: int
    kind: Literal["ADJUSTMENT", "DAMAGED"]
    quantity: Annotated[Decimal, Field(max_digits=14, decimal_places=4)]
    unit_cost: AmountOrZero | None = None
    reason: LongText


class PurchaseLine(In):
    item_id: int
    quantity: Quantity
    uom: Uom | None = None
    rate: Amount
    tax_rate_pct: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)] = Decimal("0")


class PurchaseIn(In):
    supplier_id: int
    supplier_invoice_no: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    purchase_date: date
    lines: Annotated[list[PurchaseLine], Field(min_length=1, max_length=50)]
    client_request_id: RequestId | None = None


class PurchaseReturnIn(In):
    purchase_item_id: int
    quantity: Quantity
    reason: LongText


class BomLine(In):
    item_id: int
    quantity: Quantity
    uom: Uom | None = None
    standard_rate: AmountOrZero
    one_per_output: bool = False


class BomIn(In):
    product_id: int
    batch_output_qty: Quantity
    expected_yield_pct: Annotated[Decimal, Field(gt=0, le=100, decimal_places=2)] = Decimal("100")
    effective_from: date
    lines: Annotated[list[BomLine], Field(min_length=1, max_length=50)]


class PlanIn(In):
    product_id: int
    batch_size: Quantity
    production_date: date


class Consumption(In):
    item_id: int
    actual_qty: QuantityOrZero
    damaged_qty: QuantityOrZero = Decimal("0")
    uom: Uom | None = None


class ProductionIn(In):
    product_id: int
    batch_size: Quantity
    production_date: date
    good_output: Quantity
    consumption: Annotated[list[Consumption], Field(min_length=1, max_length=50)]
    labour_cost: AmountOrZero = Decimal("0")
    utility_cost: AmountOrZero = Decimal("0")
    other_cost: AmountOrZero = Decimal("0")
    notes: Annotated[str, StringConstraints(max_length=500)] | None = None
    client_request_id: RequestId | None = None


class OrderLine(In):
    product_id: int
    quantity: Quantity
    uom: Uom | None = None
    rate: Amount | None = None


class OrderIn(In):
    customer_id: int
    lines: Annotated[list[OrderLine], Field(min_length=1, max_length=50)]
    notes: Annotated[str, StringConstraints(max_length=500)] | None = None
    submit: bool = True
    client_request_id: RequestId | None = None


class OrderUpdate(In):
    version: int
    lines: Annotated[list[OrderLine], Field(min_length=1, max_length=50)]
    notes: Annotated[str, StringConstraints(max_length=500)] | None = None


class Reason(In):
    reason: LongText


class DispatchLine(In):
    invoice_item_id: int
    quantity: Quantity


class DispatchIn(In):
    dispatch_date: date
    vehicle_number: Annotated[str, StringConstraints(max_length=20)] | None = None
    lines: list[DispatchLine] | None = None
    client_request_id: RequestId | None = None


class CreditNoteIn(In):
    invoice_item_id: int
    quantity: Quantity
    restock: bool
    reason: LongText


class Allocation(In):
    invoice_id: int
    amount: Amount


class PaymentIn(In):
    customer_id: int
    amount: Amount
    payment_date: date
    mode: Literal["CASH", "UPI", "BANK_TRANSFER", "CHEQUE"]
    reference_number: Annotated[str, StringConstraints(max_length=50)] | None = None
    allocations: list[Allocation] | None = None
    client_request_id: RequestId | None = None
