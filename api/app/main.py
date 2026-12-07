from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .routers import addressing, admin, auth, preferences, projects, server, settings, transfer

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
    allow_headers=["Content-Type", "X-CSRF-Token"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    h = response.headers
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Referrer-Policy"] = "no-referrer"
    h["Cache-Control"] = "no-store"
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
    transfer.router,
    projects.router,
    addressing.router,
    settings.public,
    settings.router,
    preferences.router,
)
for r in ROUTERS:
    app.include_router(r, prefix="/api")


@app.get("/api/health")
async def health():
    return {"status": "ok"}
