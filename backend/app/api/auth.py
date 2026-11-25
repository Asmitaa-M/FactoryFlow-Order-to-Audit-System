from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import COOKIE, current_user, ok
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import create_token, hash_password, verify_password
from app.models import User
from app.schemas.inputs import Login
from app.services.common import audit

router = APIRouter(prefix="/auth", tags=["Authentication"])
_DUMMY_HASH = hash_password("timing-equaliser")


def profile(user: User) -> dict:
    return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role.name}


@router.post("/login")
def login(body: Login, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == body.username))
    valid = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not (user and valid and user.is_active):
        audit(db, user.id if user else None, "LOGIN_FAILED", "user", user.id if user else None,
              new={"username": body.username})
        db.commit()
        raise HTTPException(401, "Invalid username or password")
    audit(db, user.id, "USER_LOGIN", "user", user.id)
    db.commit()
    token = create_token(user.id)
    response = ok({"access_token": token, "token_type": "bearer", "user": profile(user)})
    settings = get_settings()
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=settings.cookie_secure,
                        max_age=settings.jwt_expire_minutes * 60, path="/")
    return response


@router.post("/logout")
def logout():
    response = ok({"message": "Signed out"})
    response.delete_cookie(COOKIE, path="/")
    return response


@router.get("/me")
def me(user: User = Depends(current_user)):
    return ok(profile(user))
