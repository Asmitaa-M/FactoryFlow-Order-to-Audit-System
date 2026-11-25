"""Authentication and role-based access control, enforced on every protected endpoint."""
import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_token
from app.models import User
from app.services.common import jsonable

COOKIE = "ff_token"
ADMIN, SALESMAN, PRODUCTION, AUDITOR, OWNER = "ADMIN", "SALESMAN", "PRODUCTION", "AUDITOR", "OWNER"


def ok(data, status_code: int = 200) -> JSONResponse:
    """Decimals leave the API as strings, so no precision is lost to JSON floats."""
    return JSONResponse(jsonable(data), status_code=status_code)


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    header = request.headers.get("Authorization", "")
    token = header[7:] if header.startswith("Bearer ") else request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Not authenticated")
    try:
        user_id = decode_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Session expired; please sign in again")
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(401, "Invalid token")
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(401, "Account is not active")
    return user


def require(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role.name not in roles:
            raise HTTPException(403, "You do not have permission to perform this action")
        return user

    return check
