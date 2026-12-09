import asyncio
import contextlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from . import scheduled
from .config import get_settings
from .db import SessionLocal
from .i18n import Translate
from .middleware import Protections
from .routers import (
    acceptance,
    addressing,
    admin,
    auth,
    availability,
    baselines,
    calendar,
    changes,
    checks,
    comments,
    costs,
    deliverables,
    export_templates,
    exports,
    library,
    live,
    notifications,
    portal,
    preferences,
    projects,
    radius,
    registers,
    report,
    schedule,
    scheduled_reports,
    security,
    server,
    settings,
    sketches,
    sso,
    teams,
    timesheet,
    transfer,
    trash,
    views,
)

cfg = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Boucle des rapports planifiés, dans chaque processus (voir app/scheduled.py)."""
    task = asyncio.create_task(scheduled.loop(SessionLocal)) if cfg.scheduler else None
    yield
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    lifespan=lifespan,
    title="Mind Mapper API",
    version="0.1.0",
    docs_url="/api/docs" if cfg.env == "dev" else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if cfg.env == "dev" else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token", "Accept-Language"],
)
# Ajouté après CORS, donc exécuté avant : débit, taille et origine sont contrôlés en premier.
app.add_middleware(Protections)
# Ajouté en dernier, donc exécuté en premier : il voit aussi les refus de Protections.
app.add_middleware(Translate)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    h = response.headers
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "no-referrer"
    h["Cache-Control"] = "no-store"
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    h["Cross-Origin-Resource-Policy"] = "same-origin"
    if "server" in h:
        del h["server"]
    if not request.url.path.startswith("/api/docs"):
        h["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if cfg.cookie_secure:
        h["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    return response


ROUTERS = (
    auth.router,
    admin.router,
    admin.directory,
    server.router,
    server.port_router,
    security.router,
    radius.router,
    sso.router,
    sso.admin,
    transfer.router,
    trash.router,
    checks.router,
    library.router,
    report.router,
    exports.router,
    export_templates.public,
    export_templates.router,
    projects.router,
    live.router,
    acceptance.router,
    portal.team,
    portal.guest,
    schedule.router,
    baselines.router,
    availability.router,
    timesheet.router,
    scheduled_reports.router,
    comments.router,
    calendar.me,
    calendar.public,
    addressing.router,
    settings.public,
    settings.router,
    preferences.router,
    views.router,
    teams.router,
    costs.router,
    registers.router,
    changes.router,
    deliverables.router,
    notifications.me,
    notifications.admin,
    sketches.router,
    sketches.me,
    sketches.admin,
)
for r in ROUTERS:
    app.include_router(r, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok"}
