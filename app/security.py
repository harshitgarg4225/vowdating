"""Passwords and the dashboard session."""
import bcrypt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .db import get_db
from .models import User


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode()[:72], hashed.encode())
    except ValueError:
        return False


def current_user(request: Request, db: Session = Depends(get_db)):
    uid = request.session.get("uid")
    return db.get(User, uid) if uid else None


def _to_login():
    return HTTPException(status_code=303, headers={"Location": "/login"})


def admin_required(user=Depends(current_user)):
    if not user or user.role != "admin":
        raise _to_login()
    return user


def partner_required(user=Depends(current_user)):
    if not user or user.role != "partner" or not user.partner:
        raise _to_login()
    return user
