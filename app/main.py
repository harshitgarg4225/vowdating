"""VOW: the web app. Run with:  uvicorn app.main:app --reload"""
import asyncio
import os
import re
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import models, seed  # noqa: F401  (models must be imported before create_all)
from .config import settings
from . import i18n, jobs, memory
from .db import Base, SessionLocal, engine, ensure_columns
from .routes import admin, auth, biodata, member, onboard, own, partner, public, reports, services, webhooks
from .tenancy import Brand
from .ui import render


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    ensure_columns()
    os.makedirs(settings.upload_dir, exist_ok=True)
    with SessionLocal() as db:
        for p in db.query(models.Profile).filter(models.Profile.token.is_(None)):     # rows from before private links
            p.token = models.new_token()
        db.commit()
        seed.ensure_plans(db)
        seed.ensure_partner_plans(db)
        memory.seed(db)
        for old in (("#7B1E3C", "#C9A24B"), ("#EBFF57", "#9EF8E8")):                  # the defaults of the two earlier looks
            db.query(models.Partner).filter(models.Partner.color_primary == old[0], models.Partner.color_accent == old[1]).update(
                {"color_primary": Brand.primary, "color_accent": Brand.accent})
        db.commit()
        if settings.seed_demo:
            seed.seed_demo(db)
    task = asyncio.create_task(jobs.scheduler()) if settings.jobs_enabled else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="VOW", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
PRIVATE = ("/me/", "/admin", "/partner", "/start", "/account", "/reset/", "/auth/", "/signin")


@app.middleware("http")
async def language(request: Request, call_next):
    """Which language this request reads in (app/i18n.py). ?lang=xx in the address picks one and is remembered in a
    cookie for a year; a member page may also set request.state.remember_lang from the member's saved language."""
    asked = request.query_params.get("lang", "")
    token = i18n.use(i18n.choose(asked, request.cookies.get(i18n.COOKIE, ""), request.headers.get("accept-language", "")))
    try:
        response = await call_next(request)
    finally:
        i18n.reset(token)
    keep = asked if asked in i18n.CODES else getattr(request.state, "remember_lang", "")
    if keep:
        response.set_cookie(i18n.COOKIE, keep, max_age=60 * 60 * 24 * 365, samesite="lax", secure=settings.production)
    return response


@app.middleware("http")
async def safe_headers(request: Request, call_next):
    """Headers every page carries. A member's link is their login, so the address of a private page must never
    reach another site (only our origin is sent, which the map tiles need), and a private page is never cached."""
    response = await call_next(request)
    h, path = response.headers, request.url.path
    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "SAMEORIGIN")              # a partner's biodata preview is framed by our own page
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    if settings.production:
        h.setdefault("Strict-Transport-Security", "max-age=31536000")
    if path.startswith(PRIVATE) or "/me/" in path:
        h["Cache-Control"] = "no-store"
    return response


@app.middleware("http")
async def one_address(request: Request, call_next):
    """The site has one address, the one in PUBLIC_URL. A page asked for at the same name with or without www, or at the
    address Railway gave the service, is sent there, so links, sign-ins and search results all land on one name.
    A matchmaker's own domain and <slug>.<base domain> are left alone: those are sites in their own right. Only pages
    being read are moved (GET and HEAD). The health check, and anything posted, is answered where it arrived."""
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(":")[0].lower()
    home = (urlparse(settings.public_url).hostname or "").lower()
    twin = home[4:] if home.startswith("www.") else "www." + home
    if (request.method in ("GET", "HEAD") and home and host != home and request.url.path != "/healthz"
            and (host == twin or host.endswith(".up.railway.app"))):
        query = request.url.query
        return RedirectResponse(settings.public_url + request.url.path + ("?" + query if query else ""), status_code=307)
    return await call_next(request)


app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, session_cookie="vow_session",
                   max_age=60 * 60 * 24 * 14, same_site="lax", https_only=settings.production)
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")
for module in (public, services, onboard, member, own, auth, reports, admin, biodata, partner, webhooks):
    app.include_router(module.router)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True}


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code in (301, 302, 303, 307, 308):
        return RedirectResponse(exc.headers["Location"], status_code=exc.status_code)
    if request.url.path.startswith(("/api/", "/webhooks/")):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    title = "Page not found." if exc.status_code == 404 else "Something is not right."
    body = exc.detail if isinstance(exc.detail, str) and exc.detail != "Not Found" else "The page you asked for is not here."
    return render(request, "message.html", status_code=exc.status_code, brand=Brand(), title=title, body=body, note="")


def masked(path: str) -> str:
    """A page address with any private link cut out, safe to keep in a log."""
    return re.sub(r"/(me|reset|media)/[^/]+", r"/\1/...", path)[:200]


@app.exception_handler(Exception)
async def crashed(request: Request, exc: Exception):
    """Something we did not expect. The visitor gets a plain page, and the failure is kept for the Engines page."""
    try:
        with SessionLocal() as db:
            db.add(models.ErrorLog(method=request.method, path=masked(request.url.path), kind=type(exc).__name__[:80],
                                   detail=str(exc)[:300]))
            db.commit()
    except Exception:
        pass
    if request.url.path.startswith(("/api/", "/webhooks/")):
        return JSONResponse({"detail": "Something went wrong on our side."}, status_code=500)
    try:
        return render(request, "message.html", status_code=500, brand=Brand(), title="Something went wrong on our side.",
                      body="Nothing you did. Go back and try once more.", note="")
    except Exception:
        return HTMLResponse("<h1>Something went wrong on our side.</h1><p>Go back and try once more.</p>", status_code=500)
