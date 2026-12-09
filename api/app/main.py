from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .i18n import Translate
from .middleware import Protections
from .routers import (
    acceptance,
    addressing,
    admin,
    auth,
    availability,
    baselines,
    checks,
    costs,
    export_templates,
    exports,
    library,
    live,
    notifications,
    preferences,
    projects,
    radius,
    registers,
    report,
    schedule,
    security,
    server,
    settings,
    teams,
    timesheet,
    transfer,
    trash,
    views,
)

cfg = get_settings()
app = FastAPI(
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
    schedule.router,
    baselines.router,
    availability.router,
    timesheet.router,
    addressing.router,
    settings.public,
    settings.router,
    preferences.router,
    views.router,
    teams.router,
    costs.router,
    registers.router,
    notifications.me,
    notifications.admin,
)
for r in ROUTERS:
    app.include_router(r, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok"}
