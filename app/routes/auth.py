"""Login, logout and the one-time set-up of your admin account."""
import hmac
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from ..config import settings
from ..db import get_db
from ..models import User
from ..security import current_user, hash_password, verify_password
from ..tenancy import resolve_brand
from ..ui import flash, render

router = APIRouter(include_in_schema=False)
FAILS: dict[str, list[float]] = {}      # ip -> recent failed logins (in memory; fine for one small server)


def home_for(user):
    return "/admin" if user.role == "admin" else "/partner"


@router.get("/login")
def login_page(request: Request, db=Depends(get_db), user=Depends(current_user)):
    if user:
        return RedirectResponse(home_for(user), status_code=303)
    return render(request, "login.html", brand=resolve_brand(request, db), error="",
                  needs_setup=db.query(User).filter(User.role == "admin").count() == 0)


@router.post("/login")
async def login(request: Request, db=Depends(get_db)):
    form = await request.form()
    ip = request.client.host if request.client else "?"
    recent = [t for t in FAILS.get(ip, []) if t > time.time() - 600]
    error = ""
    if len(recent) >= 8:
        error = "Too many tries. Wait ten minutes and try again."
    else:
        user = db.query(User).filter(User.email == (form.get("email") or "").strip().lower()).first()
        if user and verify_password(form.get("password") or "", user.password_hash):
            request.session.clear()
            request.session["uid"] = user.id
            return RedirectResponse(home_for(user), status_code=303)
        FAILS[ip] = recent + [time.time()]
        error = "That email and password do not match."
    return render(request, "login.html", status_code=401, brand=resolve_brand(request, db), error=error, needs_setup=False)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


@router.get("/setup")
def setup_page(request: Request, db=Depends(get_db)):
    if db.query(User).filter(User.role == "admin").count():
        raise HTTPException(404)
    return render(request, "setup.html", brand=resolve_brand(request, db), error="", token_needed=bool(settings.setup_token))


@router.post("/setup")
async def setup(request: Request, db=Depends(get_db)):
    """Creates the first admin, once. Needs SETUP_TOKEN (from Railway variables) so a stranger cannot claim the site."""
    if db.query(User).filter(User.role == "admin").count():
        raise HTTPException(404)
    form = await request.form()
    email, password = (form.get("email") or "").strip().lower(), form.get("password") or ""
    error = ""
    if settings.setup_token and not hmac.compare_digest(form.get("token") or "", settings.setup_token):
        error = "That set-up code is not right. Copy SETUP_TOKEN from the web service's Variables in Railway."
    elif not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        error = "Enter your email address."
    elif len(password) < 10:
        error = "Use at least 10 characters for the password."
    elif db.query(User).filter(User.email == email).first():
        error = "That email already has a login."
    if error:
        return render(request, "setup.html", status_code=422, brand=resolve_brand(request, db), error=error,
                      token_needed=bool(settings.setup_token))
    user = User(email=email, password_hash=hash_password(password), role="admin")
    db.add(user)
    db.commit()
    request.session["uid"] = user.id
    flash(request, "Your admin account is ready.")
    return RedirectResponse("/admin", status_code=303)
