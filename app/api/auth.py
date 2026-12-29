from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_ip,
    get_current_user_optional,
    render_template,
    set_session_cookie,
    verify_csrf_from_value,
)
from app.core.database import get_db
from app.core.rate_limit import auth_rate_limiter
from app.core.security import SESSION_COOKIE_NAME, create_session_token
from app.models.user import User
from app.services.audit_service import log_action
from app.services.auth_service import AuthError, authenticate_user, register_user
from app.services.branch_service import list_branches

router = APIRouter(tags=["Authentication"])


def _parse_dob(raw: str) -> tuple[date | None, str | None]:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None, None
    try:
        return date.fromisoformat(cleaned), None
    except ValueError:
        return None, "Please enter a valid date of birth (YYYY-MM-DD)."


@router.get("/login", response_class=HTMLResponse)
def login_page(
    request: Request,
    next: str = "/dashboard",
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    if current_user:
        return RedirectResponse(url="/dashboard", status_code=303)
    return render_template(request, db, "auth/login.html", current_user=None, next_url=next)


@router.post("/login")
def login_submit(
    request: Request,
    identifier: str = Form(""),
    email: str = Form(""),
    password: str = Form(...),
    next_url: str = Form("/dashboard"),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    verify_csrf_from_value(request, csrf_token)
    login_value = (identifier or email or "").strip()
    client_ip = get_client_ip(request)
    if not auth_rate_limiter.allow(f"login:{client_ip}"):
        return render_template(
            request,
            db,
            "auth/login.html",
            status_code=429,
            error="Too many login attempts. Please wait a minute before trying again.",
            next_url=next_url,
            identifier_value=login_value,
        )

    user = authenticate_user(db, identifier=login_value, password=password, ip_address=client_ip)
    if not user:
        return render_template(
            request,
            db,
            "auth/login.html",
            status_code=401,
            error="Invalid Admission No / Employee ID / Email or password.",
            next_url=next_url,
            identifier_value=login_value,
        )

    safe_next = next_url if next_url.startswith("/") and not next_url.startswith("//") else "/dashboard"
    response = RedirectResponse(url=safe_next, status_code=303)
    set_session_cookie(response, create_session_token(user.id, user.role))
    return response


@router.get("/register", response_class=HTMLResponse)
def register_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    if current_user:
        return RedirectResponse(url="/dashboard", status_code=303)
    branches = list_branches(db, active_only=True)
    return render_template(request, db, "auth/register.html", branches=branches)


@router.post("/register")
def register_submit(
    request: Request,
    full_name: str = Form(...),
    password: str = Form(...),
    date_of_birth: str = Form(""),
    role: str = Form("STUDENT"),
    admission_no: str = Form(""),
    employee_id: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    branch_id: str = Form(""),
    class_name: str = Form(""),
    section: str = Form(""),
    student_id: str = Form(""),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
):
    verify_csrf_from_value(request, csrf_token)
    client_ip = get_client_ip(request)
    if not auth_rate_limiter.allow(f"register:{client_ip}"):
        branches = list_branches(db, active_only=True)
        return render_template(
            request,
            db,
            "auth/register.html",
            status_code=429,
            branches=branches,
            error="Too many registration attempts. Please try again shortly.",
        )

    parsed_branch_id = int(branch_id) if branch_id.strip().isdigit() else None
    parsed_dob, dob_error = _parse_dob(date_of_birth)
    form_data = {
        "full_name": full_name,
        "date_of_birth": date_of_birth,
        "role": role,
        "admission_no": admission_no,
        "employee_id": employee_id,
        "email": email,
        "phone": phone,
        "branch_id": parsed_branch_id,
        "class_name": class_name,
        "section": section,
        "student_id": student_id,
    }

    if dob_error:
        branches = list_branches(db, active_only=True)
        return render_template(
            request,
            db,
            "auth/register.html",
            status_code=400,
            branches=branches,
            error=dob_error,
            form_data=form_data,
        )

    try:
        user = register_user(
            db,
            full_name=full_name,
            password=password,
            role=role,
            branch_id=parsed_branch_id,
            date_of_birth=parsed_dob,
            admission_no=admission_no or None,
            employee_id=employee_id or None,
            email=email or None,
            phone=phone or None,
            class_name=class_name or None,
            section=section or None,
            student_id=student_id or None,
            ip_address=client_ip,
        )
    except AuthError as exc:
        branches = list_branches(db, active_only=True)
        return render_template(
            request,
            db,
            "auth/register.html",
            status_code=400,
            branches=branches,
            error=str(exc),
            form_data=form_data,
        )

    response = RedirectResponse(url="/dashboard?success=" + quote("Welcome to KMGS Lost & Found!"), status_code=303)
    set_session_cookie(response, create_session_token(user.id, user.role))
    return response


@router.post("/logout")
def logout_submit(
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    verify_csrf_from_value(request, csrf_token)
    if current_user:
        log_action(
            db,
            user_id=current_user.id,
            action="LOGOUT",
            entity_type="user",
            entity_id=current_user.id,
            ip_address=get_client_ip(request),
        )
        db.commit()
    response = RedirectResponse(url="/?success=" + quote("You have been logged out."), status_code=303)
    response.delete_cookie(SESSION_COOKIE_NAME)
    return response
