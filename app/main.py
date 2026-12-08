"""VOW: the web app. Run with:  uvicorn app.main:app --reload"""
import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from . import models, seed  # noqa: F401  (models must be imported before create_all)
from .config import settings
from . import jobs, memory
from .db import Base, SessionLocal, engine, ensure_columns
from .routes import admin, auth, biodata, member, onboard, partner, public, services, webhooks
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
        db.query(models.Partner).filter(models.Partner.color_primary == "#7B1E3C",
                                        models.Partner.color_accent == "#C9A24B").update(
            {"color_primary": Brand.primary, "color_accent": Brand.accent})      # the defaults before the redesign
        db.commit()
        if settings.seed_demo:
            seed.seed_demo(db)
    task = asyncio.create_task(jobs.scheduler()) if settings.jobs_enabled else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="VOW", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, session_cookie="vow_session",
                   max_age=60 * 60 * 24 * 14, same_site="lax", https_only=settings.production)
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")
for module in (public, services, onboard, member, auth, admin, biodata, partner, webhooks):
    app.include_router(module.router)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True}


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code in (301, 302, 303, 307, 308):
        from fastapi.responses import RedirectResponse
        return RedirectResponse(exc.headers["Location"], status_code=exc.status_code)
    if request.url.path.startswith(("/api/", "/webhooks/")):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    title = "Page not found." if exc.status_code == 404 else "Something is not right."
    body = exc.detail if isinstance(exc.detail, str) and exc.detail != "Not Found" else "The page you asked for is not here."
    return render(request, "message.html", status_code=exc.status_code, brand=Brand(), title=title, body=body, note="")
