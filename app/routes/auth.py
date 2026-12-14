"""Getting in.

  A member        has no password. Their private link (/me/<token>) is the login; this browser remembers it. If they
                  lose it: /signin sends the link to their WhatsApp number again, or opens the profile through Google
                  if they joined with Google or connected it.
  The team and    email and password at /login, or Google once connected under /account. A matchmaker who applied
  partners        through Google has no password at all (an empty hash), until they choose one. A forgotten password
                  is replaced with a link the team makes (Partners page), or by the owner with SETUP_TOKEN at /forgot.

/signin is where the site's "Sign in" leads, for everyone: with Google switched on, one button opens whatever that
Google account is connected to (a dashboard login first, otherwise a profile).

Google (services/google.py) only ever opens an account whose owner connected it. See that file for why.
"""
import hmac
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer

from .. import throttle, track
from ..config import settings
from ..db import get_db
from ..i18n import _
from ..models import Profile, User, now
from ..security import current_user, hash_password, verify_password
from ..services import google, whatsapp
from ..tenancy import resolve_brand
from ..ui import flash, render

router = APIRouter(include_in_schema=False)
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
BASE = re.compile(r"^/p/[a-z0-9-]{1,40}$")
RESET_HOURS = 24
_reset = URLSafeTimedSerializer(settings.secret_key, salt="vow-reset")


def home_for(user):
    return "/admin" if user.role == "admin" else "/partner"


def sign_in(request, user):
    request.session.clear()
    request.session["uid"] = user.id


# ---------------------------------------------------------------- the team and partners: email and password
@router.get("/login")
def login_page(request: Request, db=Depends(get_db), user=Depends(current_user)):
    if user:
        return RedirectResponse(home_for(user), status_code=303)
    return render(request, "login.html", brand=resolve_brand(request, db), error="", google=google.here(request),
                  needs_setup=db.query(User).filter(User.role == "admin").count() == 0)


@router.post("/login")
async def login(request: Request, db=Depends(get_db)):
    form = await request.form()
    key = "login:" + throttle.who(request)
    error = ""
    if throttle.used(key, 600) >= 8:
        error = "Too many tries. Wait ten minutes and try again."
    else:
        user = db.query(User).filter(User.email == (form.get("email") or "").strip().lower()).first()
        if user and verify_password(form.get("password") or "", user.password_hash):
            throttle.forget(key)
            sign_in(request, user)
            return RedirectResponse(home_for(user), status_code=303)
        throttle.allow(key, 8, 600)
        error = "That email and password do not match."
    return render(request, "login.html", status_code=401, brand=resolve_brand(request, db), error=error, needs_setup=False,
                  google=google.here(request))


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
    elif not EMAIL.match(email):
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


# ---------------------------------------------------------------- their own login: password and Google
@router.get("/account")
def account(request: Request, user=Depends(current_user)):
    if not user:
        return RedirectResponse("/login", status_code=303)
    return render(request, "account.html", user=user, title="Your login", google=google.here(request),
                  google_possible=google.enabled())


@router.post("/account")
async def account_save(request: Request, db=Depends(get_db), user=Depends(current_user)):
    if not user:
        return RedirectResponse("/login", status_code=303)
    form = await request.form()
    if form.get("disconnect"):
        if not user.password_hash:                              # they applied with Google and never chose a password: it is their only way in
            flash(request, "Choose a password first. Google is your only way in until you do.", "bad")
            return RedirectResponse("/account", status_code=303)
        user.google_sub = ""
        db.commit()
        flash(request, "Google disconnected. Your password still works.")
    elif user.password_hash and not verify_password(form.get("current") or "", user.password_hash):
        flash(request, "Your current password is not right.", "bad")
    elif len(form.get("password") or "") < 10:
        flash(request, "Use at least 10 characters for the new password.", "bad")
    else:
        user.password_hash = hash_password(form.get("password"))
        db.commit()
        flash(request, "Password changed.")
    return RedirectResponse("/account", status_code=303)


def reset_link(user) -> str:
    """A link that lets this person choose a new password. It works for a day, and stops working once used."""
    return f"{settings.public_url}/reset/" + _reset.dumps({"u": user.id, "h": user.password_hash[-10:]})


def reset_user(db, signed):
    try:
        data = _reset.loads(signed, max_age=RESET_HOURS * 3600)
    except BadSignature:
        return None
    user = db.get(User, data.get("u"))
    return user if user and user.password_hash[-10:] == data.get("h") else None


@router.get("/reset/{signed}")
def reset_page(signed: str, request: Request, db=Depends(get_db)):
    user = reset_user(db, signed)
    return render(request, "reset.html", status_code=200 if user else 410, brand=resolve_brand(request, db), who=user, error="")


@router.post("/reset/{signed}")
async def reset_save(signed: str, request: Request, db=Depends(get_db)):
    user = reset_user(db, signed)
    password = (await request.form()).get("password") or ""
    if not user or len(password) < 10:
        return render(request, "reset.html", status_code=422 if user else 410, brand=resolve_brand(request, db), who=user,
                      error="Use at least 10 characters.")
    user.password_hash = hash_password(password)
    db.commit()
    sign_in(request, user)
    flash(request, "New password saved.")
    return RedirectResponse(home_for(user), status_code=303)


@router.get("/forgot")
def forgot_page(request: Request, db=Depends(get_db)):
    return render(request, "forgot.html", brand=resolve_brand(request, db), error="", owner=bool(settings.setup_token))


@router.post("/forgot")
async def forgot(request: Request, db=Depends(get_db)):
    """The owner's own way back in: whoever can read SETUP_TOKEN in Railway already controls the site."""
    form = await request.form()
    email, password = (form.get("email") or "").strip().lower(), form.get("password") or ""
    user = db.query(User).filter(User.email == email, User.role == "admin").first()
    error = ""
    if not throttle.allow("forgot:" + throttle.who(request), 5, 600):
        error = "Too many tries. Wait ten minutes and try again."
    elif not settings.setup_token or not hmac.compare_digest(form.get("token") or "", settings.setup_token) or not user:
        error = "That email and set-up code do not match an admin login."
    elif len(password) < 10:
        error = "Use at least 10 characters for the new password."
    if error:
        return render(request, "forgot.html", status_code=422, brand=resolve_brand(request, db), error=error,
                      owner=bool(settings.setup_token))
    user.password_hash = hash_password(password)
    db.commit()
    sign_in(request, user)
    flash(request, "New password saved.")
    return RedirectResponse("/admin", status_code=303)


# ---------------------------------------------------------------- a member who has lost their link
def link_of(m) -> str:
    base = f"/p/{m.partner.slug}" if m.partner and m.partner.status == "active" else ""
    return f"{settings.public_url}{base}/me/{m.token}"


@router.get("/signin")
@router.get("/p/{slug}/signin")
def signin_page(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    brand = resolve_brand(request, db, slug, user)
    token = request.session.get("me")
    mine = db.query(Profile).filter(Profile.token == token).first() if token else None
    return render(request, "signin.html", brand=brand, google=google.here(request), sent=False, error="", mine=mine,
                  by_hand=not whatsapp.configured())


@router.post("/signin")
@router.post("/p/{slug}/signin")
async def signin(request: Request, slug: str | None = None, db=Depends(get_db), user=Depends(current_user)):
    """Send someone their private link again, to the number on their profile. The answer is the same whether or
    not that number has a profile, so this page cannot be used to find out who is a member."""
    brand = resolve_brand(request, db, slug, user)
    number = whatsapp.normalise((await request.form()).get("whatsapp") or "")
    error = ""
    if not throttle.allow("signin:" + throttle.who(request), 6, 600):
        error = "Too many tries. Wait ten minutes and try again."
    elif not number:
        error = "Enter the 10-digit mobile number you joined with."
    if error:
        return render(request, "signin.html", status_code=422, brand=brand, google=google.here(request), sent=False, error=error,
                      mine=None, by_hand=not whatsapp.configured())
    m = db.query(Profile).filter(Profile.whatsapp == number, Profile.is_demo.is_(False)).order_by(Profile.id.desc()).first()
    if m and throttle.allow("link:" + number, 1, 300):
        sent = whatsapp.send_event(db, "link_again", number, [m.first_name, link_of(m)], name=m.full_name)
        if sent.status != "sent":                               # no provider yet, or it failed: a person sends it instead
            m.link_asked_at = now()
            db.commit()
            whatsapp.ops_alert(db, f"{m.code} asked for their link again. Open Profiles and send it.")
    return render(request, "signin.html", brand=brand, google=google.here(request), sent=True, error="", mine=None,
                  by_hand=not whatsapp.configured())


# ---------------------------------------------------------------- Google
@router.get("/auth/google")
def google_start(request: Request, intent: str = "signin", base: str = ""):
    if not google.here(request):
        raise HTTPException(404)
    return RedirectResponse(google.begin(request.session, intent, base if BASE.match(base) else ""), status_code=303)


@router.get("/auth/google/callback")
def google_back(request: Request, code: str = "", state: str = "", db=Depends(get_db)):
    if not google.enabled():
        raise HTTPException(404)

    def leave(to, msg="", kind="ok"):
        if msg:
            flash(request, msg, kind)
        return RedirectResponse(to, status_code=303)

    g = google.returned(request.session, state)
    who = google.finish(code, g["nonce"]) if g and code else None
    if not who:
        return leave("/signin", _("Google sign-in was cancelled, or took too long. Try once more."), "bad")
    intent, base, sub = g["intent"], g.get("base") or "", who["sub"]

    if intent == "connect-user":
        user = db.get(User, request.session.get("uid") or 0)
        if not user:
            return leave("/login", _("Log in first, then connect Google from Your login."), "bad")
        if db.query(User).filter(User.google_sub == sub, User.id != user.id).first():
            return leave("/account", _("That Google account already opens another login."), "bad")
        user.google_sub = sub
        db.commit()
        return leave("/account", _("Google connected. %(email)s now opens this login.", email=who["email"]))

    if intent == "connect-member":
        m = db.query(Profile).filter(Profile.token == (request.session.get("me") or "-")).first()
        if not m:
            return leave("/signin", _("Open your own page first, then connect Google from You."), "bad")
        if db.query(Profile).filter(Profile.google_sub == sub, Profile.id != m.id).first():
            return leave(f"{base}/me/{m.token}/you", _("That Google account already opens another profile."), "bad")
        m.google_sub, m.email = sub, m.email or who["email"]
        db.commit()
        return leave(f"{base}/me/{m.token}/you", _("Google connected. %(email)s now opens your profile on any phone.", email=who["email"]))

    user = db.query(User).filter(User.google_sub == sub).first()
    if user:
        sign_in(request, user)
        return leave(home_for(user))
    m = db.query(Profile).filter(Profile.google_sub == sub, Profile.is_demo.is_(False)).first()
    if intent == "apply":                                       # a matchmaker applying: the form opens knowing them, and asks for no password
        if m:                                                   # one Google account opens one thing: their profile has it already
            return leave("/partners#apply", _("That Google account already opens a profile. Apply with your email and a password instead."), "bad")
        request.session["g_apply"] = {"sub": sub, "email": who["email"], "name": who["name"]}
        return leave("/partners#apply", _("Signed in as %(email)s. Fill in the rest, and Google opens your dashboard from now on.",
                                          email=who["email"]))
    if m:
        request.session["me"] = m.token
        return leave(link_of(m)[len(settings.public_url):])
    if intent == "join":                                        # new here: carry their name into the six questions
        request.session.pop("me", None)
        request.session["wiz"], request.session["skipped"] = ({"full_name": who["name"]} if who["name"] else {}), []
        request.session["google"] = {"sub": sub, "email": who["email"]}
        track.hit(db, "start")
        return leave(f"{base}/start/gender", _("Signed in as %(email)s. Six quick answers and you are in.", email=who["email"]))
    # nobody has connected this Google account. If they go on to create a profile in this sitting, it is theirs to open with
    request.session["google"] = {"sub": sub, "email": who["email"], "at": int(time.time())}     # kept for half an hour (onboard.create_from_wiz)
    if who["name"] and not request.session.get("wiz"):
        request.session["wiz"] = {"full_name": who["name"]}
    return leave(f"{base}/signin", _("No profile or login is connected to %(email)s yet.", email=who["email"]), "bad")
