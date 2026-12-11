"""FastAPI application factory.

Security model for a local app:
  * binds to 127.0.0.1 only;
  * Host header must be 127.0.0.1/localhost (blocks DNS-rebinding);
  * state-changing requests must carry `X-StickFrame: 1` - browsers cannot add a custom header
    cross-origin without a CORS preflight, and no CORS is enabled, so other websites cannot drive the API;
  * secrets are write-only through the API (status is masked; values are never returned).
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..config.settings import APP_NAME, APP_VERSION, PORT
from ..core.logging_setup import get_logger, setup_logging
from ..core.paths import FRONTEND_DIST, PathSecurityError, ensure_dirs
from ..database.migrations import migrate
from ..providers.base import ProviderError

log = get_logger("api")
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "testserver"}


def startup(start_workers: bool = True) -> None:
    ensure_dirs()
    setup_logging()
    migrate()
    from ..database.backup import backup_database
    backup_database()
    from ..providers.service import seed
    seed()
    from ..assets.library import seed_library
    seed_library()
    from ..jobs import handlers  # noqa: F401 - registers job kinds
    from ..jobs.queue import manager, recover_on_startup
    recover_on_startup()
    if start_workers:
        manager.start()


def create_app(start_workers: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        startup(start_workers)
        log.info("StickFrame Studio started", extra={"port": PORT})
        yield
        from ..jobs.queue import manager
        manager.stop()

    app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=lifespan, docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").split(":")[0].strip("[]")
        if host not in ALLOWED_HOSTS:
            return JSONResponse({"detail": "Host not allowed"}, status_code=403)
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/"):
            if request.headers.get("x-stickframe") != "1":
                return JSONResponse({"detail": "Missing X-StickFrame header"}, status_code=403)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Frame-Options"] = "DENY"
        return resp

    @app.exception_handler(ProviderError)
    async def provider_error(_: Request, exc: ProviderError):
        return JSONResponse({"detail": str(exc), "error": exc.to_dict()}, status_code=502 if exc.recoverable else 409)

    @app.exception_handler(PathSecurityError)
    async def path_error(_: Request, exc: PathSecurityError):
        return JSONResponse({"detail": str(exc)}, status_code=403)

    @app.exception_handler(KeyError)
    async def key_error(_: Request, exc: KeyError):
        return JSONResponse({"detail": f"Not found: {exc.args[0] if exc.args else ''}"}, status_code=404)

    @app.exception_handler(ValueError)
    async def value_error(_: Request, exc: ValueError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(PermissionError)
    async def perm_error(_: Request, exc: PermissionError):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    from . import routes_media, routes_painting, routes_projects, routes_providers, routes_system
    for mod in (routes_system, routes_providers, routes_projects, routes_media, routes_painting):
        app.include_router(mod.router, prefix="/api")

    if (FRONTEND_DIST / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            f = (FRONTEND_DIST / path).resolve()
            if path and f.is_file() and FRONTEND_DIST.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(FRONTEND_DIST / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        async def no_ui():
            return JSONResponse({"detail": "Frontend not built. Run build.bat (or npm run build in frontend/)."}, status_code=503)

    return app
