from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    generate_csrf_token,
    validate_csrf_token,
    verify_session_token,
)
from app.models.user import User, UserRole
from app.repositories.user_repository import UserRepository
from app.services.notification_service import unread_notification_count

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


class RedirectToLoginException(Exception):
    def __init__(self, next_url: str = "/"):
        self.next_url = next_url


class ForbiddenWebException(Exception):
    def __init__(self, detail: str = "You do not have permission to access this resource."):
        self.detail = detail


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def get_csrf_token(request: Request) -> str:
    token = getattr(request.state, "csrf_token", None)
    if token:
        return token
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    if cookie_token:
        request.state.csrf_token = cookie_token
        return cookie_token
    new_token = generate_csrf_token()
    request.state.csrf_token = new_token
    request.state.set_csrf_cookie = True
    return new_token


def verify_csrf_from_value(request: Request, form_csrf_token: str | None) -> None:
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    if not validate_csrf_token(form_csrf_token, cookie_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or expired security token (CSRF). Please refresh and try again.",
        )


def get_current_user_optional(
    request: Request, db: Session = Depends(get_db)
) -> User | None:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    payload = verify_session_token(token)
    if not payload:
        return None
    user = UserRepository(db).get_by_id(int(payload["uid"]))
    if not user or not user.is_active:
        return None
    return user


def require_web_user(
    request: Request, user: User | None = Depends(get_current_user_optional)
) -> User:
    if not user:
        next_path = quote(request.url.path + (f"?{request.url.query}" if request.url.query else ""))
        raise RedirectToLoginException(next_url=next_path)
    return user


def require_api_user(user: User | None = Depends(get_current_user_optional)) -> User:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return user


def require_web_roles(*roles: str):
    allowed = set(roles)

    def _checker(user: User = Depends(require_web_user)) -> User:
        if user.role not in allowed:
            raise ForbiddenWebException("Your account role does not have access to this page.")
        return user

    return _checker


def require_api_roles(*roles: str):
    allowed = set(roles)

    def _checker(user: User = Depends(require_api_user)) -> User:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this operation.",
            )
        return user

    return _checker


def build_template_context(
    request: Request,
    db: Session,
    current_user: User | None,
    **extra: Any,
) -> dict[str, Any]:
    csrf_token = get_csrf_token(request)
    unread_count = unread_notification_count(db, current_user.id) if current_user else 0
    is_admin = bool(
        current_user and current_user.role in {UserRole.BRANCH_ADMIN.value, UserRole.SUPER_ADMIN.value}
    )
    is_staff = bool(
        current_user
        and current_user.role in {UserRole.TEACHER.value, UserRole.BRANCH_ADMIN.value, UserRole.SUPER_ADMIN.value}
    )
    ctx = {
        "request": request,
        "app_name": settings.APP_NAME,
        "app_tagline": settings.APP_TAGLINE,
        "current_user": current_user,
        "csrf_token": csrf_token,
        "unread_count": unread_count,
        "is_admin": is_admin,
        "is_staff": is_staff,
        "flash_success": request.query_params.get("success"),
        "flash_error": request.query_params.get("error"),
    }
    ctx.update(extra)
    return ctx


def render_template(
    request: Request,
    db: Session,
    template_name: str,
    current_user: User | None = None,
    status_code: int = 200,
    **extra: Any,
):
    context = build_template_context(request, db, current_user, **extra)
    response = templates.TemplateResponse(request, template_name, context, status_code=status_code)
    if getattr(request.state, "set_csrf_cookie", False) or not request.cookies.get(CSRF_COOKIE_NAME):
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=context["csrf_token"],
            httponly=False,
            samesite="lax",
            secure=settings.COOKIE_SECURE,
            max_age=settings.SESSION_MAX_AGE,
        )
    return response


def set_session_cookie(response: RedirectResponse, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        max_age=settings.SESSION_MAX_AGE,
    )
