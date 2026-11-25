"""FactoryFlow API."""
import logging

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DataError, IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.api import auth, insights, inventory, masters, sales
from app.core.database import get_db
from app.core.errors import BusinessError

log = logging.getLogger("factoryflow")

app = FastAPI(title="FactoryFlow - Order-to-Audit API", version="1.0.0",
              docs_url="/api/docs", openapi_url="/api/openapi.json")

api = APIRouter(prefix="/api")
for module in (auth, masters, inventory, sales, insights):
    api.include_router(module.router)


@api.get("/health", tags=["Health"])
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


app.include_router(api)


def _error(status: int, message: str, errors=None) -> JSONResponse:
    return JSONResponse({"detail": message, "errors": errors}, status_code=status)


@app.exception_handler(BusinessError)
def business_error(_: Request, exc: BusinessError):
    return _error(exc.status_code, exc.message, exc.details)


@app.exception_handler(IntegrityError)
def integrity_error(_: Request, exc: IntegrityError):
    log.warning("Integrity error: %s", exc.orig)
    return _error(409, "The change conflicts with existing data (possibly a duplicate submission)")


@app.exception_handler(DataError)
def data_error(_: Request, exc: DataError):
    log.warning("Data error: %s", exc.orig)
    return _error(422, "A value is out of range")


@app.exception_handler(OperationalError)
def operational_error(_: Request, exc: OperationalError):
    log.error("Database error: %s", exc.orig)
    return _error(503, "The database is busy or unavailable; please retry")
