from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.api import admin, api_v1, auth, claims, items, notifications, pages
from app.api.deps import (
    ForbiddenWebException,
    RedirectToLoginException,
    get_current_user_optional,
    render_template,
)
from app.core.config import settings
from app.core.database import get_db
from app.core.logging import logger
from app.models.user import User

APP_DIR = Path(__file__).resolve().parent


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        description=settings.APP_TAGLINE,
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    static_dir = APP_DIR / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    upload_dir = settings.upload_path
    app.mount("/uploads", StaticFiles(directory=str(upload_dir)), name="uploads")

    app.include_router(api_v1.router)
    app.include_router(pages.router)
    app.include_router(auth.router)
    app.include_router(items.router)
    app.include_router(claims.router)
    app.include_router(notifications.router)
    app.include_router(admin.router)

    def _resolve_db_session(request: Request):
        provider = request.app.dependency_overrides.get(get_db, get_db)
        gen = provider()
        db = next(gen)
        return gen, db

    def _close_db_session(gen, db) -> None:
        try:
            next(gen, None)
        except Exception:
            pass
        finally:
            try:
                db.close()
            except Exception:
                pass

    @app.exception_handler(RedirectToLoginException)
    async def redirect_login_handler(_request: Request, exc: RedirectToLoginException):
        return RedirectResponse(url=f"/login?next={exc.next_url}", status_code=303)

    @app.exception_handler(ForbiddenWebException)
    async def forbidden_web_handler(
        request: Request,
        exc: ForbiddenWebException,
    ):
        gen, db = _resolve_db_session(request)
        try:
            user = get_current_user_optional(request, db)
            return render_template(
                request,
                db,
                "errors/403.html",
                current_user=user,
                status_code=403,
                error_detail=exc.detail,
            )
        finally:
            _close_db_session(gen, db)

    @app.exception_handler(404)
    async def not_found_handler(request: Request, exc: HTTPException):
        if request.url.path.startswith("/api/"):
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=404, content={"detail": getattr(exc, "detail", "Not found")})
        gen, db = _resolve_db_session(request)
        try:
            user = get_current_user_optional(request, db)
            return render_template(request, db, "errors/404.html", current_user=user, status_code=404)
        finally:
            _close_db_session(gen, db)

    @app.exception_handler(403)
    async def forbidden_handler(request: Request, exc: HTTPException):
        if request.url.path.startswith("/api/"):
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=403, content={"detail": getattr(exc, "detail", "Forbidden")})
        gen, db = _resolve_db_session(request)
        try:
            user = get_current_user_optional(request, db)
            return render_template(
                request,
                db,
                "errors/403.html",
                current_user=user,
                status_code=403,
                error_detail=getattr(exc, "detail", "Forbidden"),
            )
        finally:
            _close_db_session(gen, db)

    @app.exception_handler(Exception)
    async def server_error_handler(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s: %s", request.url.path, exc)
        if request.url.path.startswith("/api/"):
            from fastapi.responses import JSONResponse
            return JSONResponse(status_code=500, content={"detail": "Internal server error"})
        gen, db = _resolve_db_session(request)
        try:
            user = get_current_user_optional(request, db)
            return render_template(request, db, "errors/500.html", current_user=user, status_code=500)
        finally:
            _close_db_session(gen, db)

    return app


app = create_app()
