from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ADMIN, AUDITOR, OWNER, PRODUCTION, SALESMAN, current_user, ok, require
from app.api.serializers import columns
from app.core.database import get_db
from app.core.errors import BusinessError, Conflict
from app.models import (Customer, Item, PackagingMaterial, Product, ProductPrice, RawMaterial, Role, Supplier,
                        UnitConversion, UnitOfMeasure, User)
from app.schemas.inputs import ConversionIn, CustomerIn, ItemIn, ItemUpdate, PriceIn, SupplierIn
from app.services.common import audit, get_or_404
from app.services.orders import price_for
from app.utils.dates import today_ist

router = APIRouter(tags=["Masters"])


@router.get("/customers")
def customers(db: Session = Depends(get_db), user: User = Depends(require(ADMIN, SALESMAN, AUDITOR, OWNER))):
    stmt = select(Customer).order_by(Customer.name)
    if user.role.name == SALESMAN:
        stmt = stmt.where(Customer.salesman_id == user.id, Customer.is_active)
    return ok([columns(c) for c in db.scalars(stmt)])


def _check_salesman(db: Session, salesman_id: int | None):
    if salesman_id is not None:
        user = db.get(User, salesman_id)
        if user is None or user.role.name != SALESMAN:
            raise BusinessError("salesman_id must refer to a salesman")


def _save(db: Session, user: User, model, body, entity: str, record=None):
    data = body.model_dump()
    clash = db.scalar(select(model).where(model.code == data["code"]))
    if clash and clash is not record:
        raise Conflict(f"Code {data['code']} is already in use")
    if record is None:
        record, old = model(**data, created_by=user.id), None
        db.add(record)
    else:
        old = {k: getattr(record, k) for k in data}
        for key, value in data.items():
            setattr(record, key, value)
        record.updated_by = user.id
    db.flush()
    audit(db, user.id, f"{entity.upper()}_{'UPDATED' if old else 'CREATED'}", entity, record.id, old, data)
    db.commit()
    db.refresh(record)
    return ok(columns(record), 200 if old else 201)


@router.post("/customers")
def create_customer(body: CustomerIn, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    _check_salesman(db, body.salesman_id)
    return _save(db, user, Customer, body, "customer")


@router.put("/customers/{customer_id}")
def update_customer(customer_id: int, body: CustomerIn, db: Session = Depends(get_db),
                    user: User = Depends(require(ADMIN))):
    _check_salesman(db, body.salesman_id)
    return _save(db, user, Customer, body, "customer", get_or_404(db, Customer, customer_id))


@router.get("/suppliers")
def suppliers(db: Session = Depends(get_db), _: User = Depends(require(ADMIN, PRODUCTION, AUDITOR, OWNER))):
    return ok([columns(s) for s in db.scalars(select(Supplier).order_by(Supplier.name))])


@router.post("/suppliers")
def create_supplier(body: SupplierIn, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    return _save(db, user, Supplier, body, "supplier")


@router.put("/suppliers/{supplier_id}")
def update_supplier(supplier_id: int, body: SupplierIn, db: Session = Depends(get_db),
                    user: User = Depends(require(ADMIN))):
    return _save(db, user, Supplier, body, "supplier", get_or_404(db, Supplier, supplier_id))


@router.get("/salesmen")
def salesmen(db: Session = Depends(get_db), _: User = Depends(require(ADMIN))):
    stmt = select(User).join(Role).where(Role.name == SALESMAN).order_by(User.full_name)
    return ok([{"id": u.id, "full_name": u.full_name} for u in db.scalars(stmt)])


@router.get("/products")
def products(customer_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Sellable products with the selling price that applies to the chosen customer."""
    customer = db.get(Customer, customer_id) if customer_id else None
    if customer and user.role.name == SALESMAN and customer.salesman_id != user.id:
        customer = None
    result = []
    for product in db.scalars(select(Product).join(Item).where(Item.is_active).order_by(Item.name)):
        try:
            price = price_for(db, product.item_id, customer.customer_type if customer else "RETAILER", today_ist())
        except BusinessError:
            price = None
        units = [product.item.base_uom, *db.scalars(select(UnitConversion.from_uom).where(
            UnitConversion.item_id == product.item_id, UnitConversion.to_uom == product.item.base_uom))]
        conversions = {c.from_uom: c.factor for c in db.scalars(select(UnitConversion).where(
            UnitConversion.item_id == product.item_id, UnitConversion.to_uom == product.item.base_uom))}
        result.append({"id": product.item_id, "code": product.item.code, "name": product.item.name,
                       "uom": product.item.base_uom, "hsn_code": product.hsn_code, "pack_size": product.pack_size,
                       "price": price, "units": units, "conversions": conversions})
    return ok(result)


@router.get("/items")
def items(db: Session = Depends(get_db), _: User = Depends(require(ADMIN, PRODUCTION, AUDITOR, OWNER))):
    return ok([columns(i) for i in db.scalars(select(Item).order_by(Item.item_type, Item.name))])


@router.post("/items")
def create_item(body: ItemIn, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    if db.scalar(select(Item.id).where(Item.code == body.code)):
        raise Conflict(f"Code {body.code} is already in use")
    get_or_404(db, UnitOfMeasure, body.base_uom, "Unit")
    if body.item_type == "FINISHED" and not (body.hsn_code and body.pack_size):
        raise BusinessError("Finished products need an HSN code and pack size")
    item = Item(code=body.code, name=body.name, item_type=body.item_type, base_uom=body.base_uom,
                reorder_level=body.reorder_level, created_by=user.id)
    db.add(item)
    db.flush()
    if body.item_type == "FINISHED":
        db.add(Product(item_id=item.id, hsn_code=body.hsn_code, pack_size=body.pack_size))
    else:
        model = RawMaterial if body.item_type == "RAW" else PackagingMaterial
        db.add(model(item_id=item.id, hsn_code=body.hsn_code))
    audit(db, user.id, "ITEM_CREATED", "item", item.id, new=body.model_dump())
    db.commit()
    db.refresh(item)
    return ok(columns(item), 201)


@router.put("/items/{item_id}")
def update_item(item_id: int, body: ItemUpdate, db: Session = Depends(get_db),
                user: User = Depends(require(ADMIN))):
    """Stock figures are not editable here; they change only through stock movements."""
    item = get_or_404(db, Item, item_id, "Item")
    old = {"name": item.name, "reorder_level": item.reorder_level, "is_active": item.is_active}
    item.name, item.reorder_level, item.is_active = body.name, body.reorder_level, body.is_active
    item.updated_by = user.id
    audit(db, user.id, "ITEM_UPDATED", "item", item.id, old, body.model_dump())
    db.commit()
    db.refresh(item)
    return ok(columns(item))


@router.get("/prices")
def prices(db: Session = Depends(get_db), _: User = Depends(require(ADMIN, AUDITOR, OWNER))):
    stmt = select(ProductPrice, Item.name).join(Item, Item.id == ProductPrice.product_id).order_by(
        Item.name, ProductPrice.effective_from.desc())
    return ok([{**columns(p), "product": name} for p, name in db.execute(stmt)])


@router.post("/prices")
def create_price(body: PriceIn, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    get_or_404(db, Product, body.product_id)
    price = ProductPrice(**body.model_dump(), created_by=user.id)
    db.add(price)
    db.flush()
    audit(db, user.id, "PRICE_CREATED", "product_price", price.id, new=body.model_dump())
    db.commit()
    db.refresh(price)
    return ok(columns(price), 201)


@router.get("/units")
def units(db: Session = Depends(get_db), _: User = Depends(current_user)):
    conversions = db.execute(select(UnitConversion, Item.name).outerjoin(Item, Item.id == UnitConversion.item_id))
    return ok({"units": [columns(u) for u in db.scalars(select(UnitOfMeasure).order_by(UnitOfMeasure.code))],
               "conversions": [{**columns(c), "item": name} for c, name in conversions]})


@router.post("/unit-conversions")
def create_conversion(body: ConversionIn, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    for code in (body.from_uom, body.to_uom):
        get_or_404(db, UnitOfMeasure, code, "Unit")
    if body.from_uom == body.to_uom:
        raise BusinessError("Units must differ")
    conversion = UnitConversion(**body.model_dump())
    db.add(conversion)
    db.flush()
    audit(db, user.id, "CONVERSION_CREATED", "unit_conversion", conversion.id, new=body.model_dump())
    db.commit()
    return ok(columns(conversion), 201)
