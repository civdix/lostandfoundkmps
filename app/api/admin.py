import math
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    get_client_ip,
    render_template,
    require_web_roles,
    verify_csrf_from_value,
)
from app.core.database import get_db
from app.models.audit_log import AuditLog
from app.models.item import ItemStatus
from app.models.user import User, UserRole
from app.repositories.claim_repository import ClaimRepository
from app.repositories.item_repository import ItemRepository
from app.repositories.user_repository import UserRepository
from app.services.analytics_service import get_overview_analytics
from app.services.audit_service import log_action
from app.services.auth_service import AuthError, admin_create_user
from app.services.branch_service import (
    BranchError,
    create_branch,
    list_branches,
    set_branch_active,
    update_branch,
)
from app.services.category_service import (
    CategoryError,
    create_category,
    list_categories,
    toggle_category,
)
from app.services.claim_service import ClaimError, record_handover, review_claim
from app.services.item_service import (
    ItemError,
    approve_found_item,
    reject_item,
    update_item_lifecycle_status,
)
from app.services.qr_service import generate_qr_png_bytes

router = APIRouter(prefix="/admin", tags=["Admin"])

ADMIN_ONLY = require_web_roles(UserRole.BRANCH_ADMIN.value, UserRole.SUPER_ADMIN.value)
STAFF_OR_ADMIN = require_web_roles(
    UserRole.TEACHER.value, UserRole.BRANCH_ADMIN.value, UserRole.SUPER_ADMIN.value
)
SUPER_ADMIN_ONLY = require_web_roles(UserRole.SUPER_ADMIN.value)


def _scoped_branch_id(user: User) -> int | None:
    if user.role == UserRole.BRANCH_ADMIN.value:
        return user.branch_id
    return None


@router.get("", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    branch_scope = _scoped_branch_id(current_user)
    analytics = get_overview_analytics(db, branch_id=branch_scope)
    pending_items, _ = ItemRepository(db).search_items(
        item_type=None,
        branch_id=branch_scope,
        status=ItemStatus.PENDING_REVIEW.value,
        limit=8,
        offset=0,
    )
    pending_claims, _ = ClaimRepository(db).list_claims(
        branch_id=branch_scope,
        status="PENDING",
        limit=8,
        offset=0,
    )
    recent_logs = list(
        db.scalars(
            select(AuditLog)
            .options(joinedload(AuditLog.user))
            .order_by(AuditLog.created_at.desc())
            .limit(8)
        )
        .unique()
        .all()
    )
    return render_template(
        request,
        db,
        "admin/dashboard.html",
        current_user=current_user,
        analytics=analytics,
        pending_items=pending_items,
        pending_claims=pending_claims,
        recent_logs=recent_logs,
        is_super_admin=(current_user.role == UserRole.SUPER_ADMIN.value),
    )


@router.get("/items", response_class=HTMLResponse)
def admin_items_page(
    request: Request,
    status: str = "",
    item_type: str = "",
    branch_id: str = "",
    q: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    page = max(1, page)
    page_size = 20
    branch_scope = _scoped_branch_id(current_user)
    if branch_scope is None and branch_id.strip().isdigit():
        branch_scope = int(branch_id)

    items, total = ItemRepository(db).search_items(
        keyword=q or None,
        item_type=item_type or None,
        branch_id=branch_scope,
        status=status or None,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    branches = list_branches(db, active_only=False)
    total_pages = max(1, math.ceil(total / page_size))

    return render_template(
        request,
        db,
        "admin/items.html",
        current_user=current_user,
        items=items,
        total=total,
        page=page,
        total_pages=total_pages,
        branches=branches,
        statuses=[s.value for s in ItemStatus],
        filters={"status": status, "item_type": item_type, "branch_id": branch_scope, "q": q},
    )


@router.post("/items/{item_id}/approve")
def admin_approve_item(
    item_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(STAFF_OR_ADMIN),
):
    verify_csrf_from_value(request, csrf_token)
    try:
        item, matches = approve_found_item(
            db, admin=current_user, item_id=item_id, ip_address=get_client_ip(request)
        )
    except ItemError as exc:
        return RedirectResponse(url="/admin/items?error=" + quote(str(exc)), status_code=303)

    msg = f"Item {item.item_code} approved and published."
    if matches:
        msg += f" SmartMatch notified {len(matches)} lost item reporter(s)."
    referer = request.headers.get("referer")
    target = "/admin/items" if not referer or "/dashboard" not in referer else "/dashboard"
    return RedirectResponse(url=f"{target}?success=" + quote(msg), status_code=303)


@router.post("/items/{item_id}/reject")
def admin_reject_item(
    item_id: int,
    request: Request,
    reason: str = Form(""),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    verify_csrf_from_value(request, csrf_token)
    try:
        item = reject_item(
            db, admin=current_user, item_id=item_id, reason=reason, ip_address=get_client_ip(request)
        )
    except ItemError as exc:
        return RedirectResponse(url="/admin/items?error=" + quote(str(exc)), status_code=303)

    return RedirectResponse(
        url="/admin/items?success=" + quote(f"Item {item.item_code} marked as rejected."),
        status_code=303,
    )


@router.post("/items/{item_id}/status")
def admin_update_item_status(
    item_id: int,
    request: Request,
    new_status: str = Form(...),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    verify_csrf_from_value(request, csrf_token)
    try:
        item = update_item_lifecycle_status(
            db, admin=current_user, item_id=item_id, new_status=new_status, ip_address=get_client_ip(request)
        )
    except ItemError as exc:
        return RedirectResponse(url="/admin/items?error=" + quote(str(exc)), status_code=303)

    return RedirectResponse(
        url="/admin/items?success=" + quote(f"Item {item.item_code} status updated to {item.status}."),
        status_code=303,
    )


@router.post("/items/{item_id}/handover")
def admin_handover_item(
    item_id: int,
    request: Request,
    returned_to: str = Form(...),
    handover_notes: str = Form(""),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(STAFF_OR_ADMIN),
):
    verify_csrf_from_value(request, csrf_token)
    try:
        item = record_handover(
            db,
            item_id=item_id,
            admin=current_user,
            returned_to=returned_to,
            handover_notes=handover_notes or None,
            ip_address=get_client_ip(request),
        )
    except ClaimError as exc:
        return RedirectResponse(url=f"/items/{item_id}?error=" + quote(str(exc)), status_code=303)

    return RedirectResponse(
        url=f"/items/{item.item_code}?success="
        + quote(f"Handover recorded. {item.item_code} is now RETURNED."),
        status_code=303,
    )


@router.get("/claims", response_class=HTMLResponse)
def admin_claims_page(
    request: Request,
    status: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    page = max(1, page)
    page_size = 20
    branch_scope = _scoped_branch_id(current_user)
    claims, total = ClaimRepository(db).list_claims(
        branch_id=branch_scope,
        status=status or None,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    total_pages = max(1, math.ceil(total / page_size))
    return render_template(
        request,
        db,
        "admin/claims.html",
        current_user=current_user,
        claims=claims,
        total=total,
        page=page,
        total_pages=total_pages,
        filter_status=status,
    )


@router.post("/claims/{claim_id}/review")
def admin_review_claim(
    claim_id: int,
    request: Request,
    action: str = Form(...),
    review_notes: str = Form(""),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(STAFF_OR_ADMIN),
):
    verify_csrf_from_value(request, csrf_token)
    try:
        claim = review_claim(
            db,
            claim_id=claim_id,
            reviewer=current_user,
            action=action,
            review_notes=review_notes or None,
            ip_address=get_client_ip(request),
        )
    except ClaimError as exc:
        return RedirectResponse(url=f"/claims/{claim_id}?error=" + quote(str(exc)), status_code=303)

    return RedirectResponse(
        url=f"/claims/{claim.id}?success=" + quote(f"Claim #{claim.id} updated: {claim.status}."),
        status_code=303,
    )


@router.get("/users", response_class=HTMLResponse)
def admin_users_page(
    request: Request,
    role: str = "",
    q: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    page = max(1, page)
    page_size = 20
    branch_scope = _scoped_branch_id(current_user)
    users, total = UserRepository(db).list_users(
        branch_id=branch_scope,
        role=role or None,
        search=q or None,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    branches = list_branches(db, active_only=False)
    total_pages = max(1, math.ceil(total / page_size))
    return render_template(
        request,
        db,
        "admin/users.html",
        current_user=current_user,
        users=users,
        total=total,
        page=page,
        total_pages=total_pages,
        branches=branches,
        roles=[r.value for r in UserRole],
        filters={"role": role, "q": q},
    )


@router.post("/users/create")
def admin_create_user_route(
    request: Request,
    full_name: str = Form(...),
    email: str = Form(""),
    admission_no: str = Form(""),
    employee_id: str = Form(""),
    date_of_birth: str = Form(""),
    phone: str = Form(""),
    password: str = Form(...),
    role: str = Form(...),
    branch_id: str = Form(""),
    class_name: str = Form(""),
    section: str = Form(""),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    verify_csrf_from_value(request, csrf_token)
    parsed_branch = int(branch_id) if branch_id.strip().isdigit() else None
    parsed_dob = None
    if date_of_birth.strip():
        try:
            parsed_dob = date.fromisoformat(date_of_birth.strip())
        except ValueError:
            return RedirectResponse(
                url="/admin/users?error=" + quote("Invalid date of birth format."),
                status_code=303,
            )
    try:
        user = admin_create_user(
            db,
            actor=current_user,
            full_name=full_name,
            email=email or None,
            admission_no=admission_no or None,
            employee_id=employee_id or None,
            date_of_birth=parsed_dob,
            phone=phone or None,
            password=password,
            role=role,
            branch_id=parsed_branch,
            class_name=class_name or None,
            section=section or None,
            ip_address=get_client_ip(request),
        )
    except AuthError as exc:
        return RedirectResponse(url="/admin/users?error=" + quote(str(exc)), status_code=303)

    return RedirectResponse(
        url="/admin/users?success=" + quote(f"User {user.full_name} ({user.role}) created."),
        status_code=303,
    )


@router.post("/users/{user_id}/toggle")
def admin_toggle_user(
    user_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    verify_csrf_from_value(request, csrf_token)
    user = UserRepository(db).get_by_id(user_id)
    if not user:
        return RedirectResponse(url="/admin/users?error=" + quote("User not found."), status_code=303)
    if current_user.role == UserRole.BRANCH_ADMIN.value and user.branch_id != current_user.branch_id:
        raise HTTPException(status_code=403, detail="Cannot manage users from another branch.")
    if user.id == current_user.id:
        return RedirectResponse(url="/admin/users?error=" + quote("You cannot deactivate your own account."), status_code=303)

    user.is_active = not user.is_active
    log_action(
        db,
        user_id=current_user.id,
        action="USER_STATUS_TOGGLED",
        entity_type="user",
        entity_id=user.id,
        metadata={"is_active": user.is_active},
        ip_address=get_client_ip(request),
    )
    db.commit()
    return RedirectResponse(
        url="/admin/users?success=" + quote(f"User {user.full_name} {'activated' if user.is_active else 'deactivated'}."),
        status_code=303,
    )


@router.get("/branches", response_class=HTMLResponse)
def admin_branches_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    branches = list_branches(db, active_only=False)
    return render_template(
        request,
        db,
        "admin/branches.html",
        current_user=current_user,
        branches=branches,
        is_super_admin=(current_user.role == UserRole.SUPER_ADMIN.value),
    )


@router.post("/branches/create")
def admin_create_branch_route(
    request: Request,
    name: str = Form(...),
    short_name: str = Form(...),
    location: str = Form(...),
    address: str = Form(""),
    contact_email: str = Form(""),
    contact_phone: str = Form(""),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(SUPER_ADMIN_ONLY),
):
    verify_csrf_from_value(request, csrf_token)
    try:
        branch = create_branch(
            db,
            actor=current_user,
            name=name,
            short_name=short_name,
            location=location,
            address=address or None,
            contact_email=contact_email or None,
            contact_phone=contact_phone or None,
            ip_address=get_client_ip(request),
        )
    except BranchError as exc:
        return RedirectResponse(url="/admin/branches?error=" + quote(str(exc)), status_code=303)

    return RedirectResponse(
        url="/admin/branches?success=" + quote(f"Branch '{branch.name}' created."),
        status_code=303,
    )


@router.post("/branches/{branch_id}/update")
def admin_update_branch_route(
    branch_id: int,
    request: Request,
    name: str = Form(...),
    short_name: str = Form(...),
    location: str = Form(...),
    address: str = Form(""),
    contact_email: str = Form(""),
    contact_phone: str = Form(""),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(SUPER_ADMIN_ONLY),
):
    verify_csrf_from_value(request, csrf_token)
    try:
        branch = update_branch(
            db,
            actor=current_user,
            branch_id=branch_id,
            name=name,
            short_name=short_name,
            location=location,
            address=address or None,
            contact_email=contact_email or None,
            contact_phone=contact_phone or None,
            ip_address=get_client_ip(request),
        )
    except BranchError as exc:
        return RedirectResponse(url="/admin/branches?error=" + quote(str(exc)), status_code=303)

    return RedirectResponse(
        url="/admin/branches?success=" + quote(f"Branch '{branch.short_name}' updated."),
        status_code=303,
    )


@router.post("/branches/{branch_id}/toggle")
def admin_toggle_branch_route(
    branch_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(SUPER_ADMIN_ONLY),
):
    verify_csrf_from_value(request, csrf_token)
    branches = {b.id: b for b in list_branches(db, active_only=False)}
    branch = branches.get(branch_id)
    if not branch:
        return RedirectResponse(url="/admin/branches?error=" + quote("Branch not found."), status_code=303)
    try:
        updated = set_branch_active(
            db,
            actor=current_user,
            branch_id=branch_id,
            is_active=not branch.is_active,
            ip_address=get_client_ip(request),
        )
    except BranchError as exc:
        return RedirectResponse(url="/admin/branches?error=" + quote(str(exc)), status_code=303)

    state = "reactivated" if updated.is_active else "deactivated"
    return RedirectResponse(
        url="/admin/branches?success=" + quote(f"Branch '{updated.short_name}' {state}."),
        status_code=303,
    )


@router.get("/branches/{branch_id}/qr")
def branch_station_qr(
    branch_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    base_url = str(request.base_url).rstrip("/")
    png_bytes = generate_qr_png_bytes(f"/items/report/found?branch_id={branch_id}", base_url=base_url)
    return Response(content=png_bytes, media_type="image/png")


@router.get("/categories", response_class=HTMLResponse)
def admin_categories_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(SUPER_ADMIN_ONLY),
):
    categories = list_categories(db, active_only=False)
    return render_template(
        request,
        db,
        "admin/categories.html",
        current_user=current_user,
        categories=categories,
    )


@router.post("/categories/create")
def admin_create_category_route(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    is_sensitive: str = Form(""),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(SUPER_ADMIN_ONLY),
):
    verify_csrf_from_value(request, csrf_token)
    try:
        cat = create_category(
            db,
            actor=current_user,
            name=name,
            description=description or None,
            is_sensitive=(is_sensitive == "on"),
            ip_address=get_client_ip(request),
        )
    except CategoryError as exc:
        return RedirectResponse(url="/admin/categories?error=" + quote(str(exc)), status_code=303)

    return RedirectResponse(
        url="/admin/categories?success=" + quote(f"Category '{cat.name}' added."),
        status_code=303,
    )


@router.post("/categories/{category_id}/toggle")
def admin_toggle_category_route(
    category_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(SUPER_ADMIN_ONLY),
):
    verify_csrf_from_value(request, csrf_token)
    try:
        cat = toggle_category(db, actor=current_user, category_id=category_id, ip_address=get_client_ip(request))
    except CategoryError as exc:
        return RedirectResponse(url="/admin/categories?error=" + quote(str(exc)), status_code=303)

    return RedirectResponse(
        url="/admin/categories?success=" + quote(f"Category '{cat.name}' {'enabled' if cat.is_active else 'disabled'}."),
        status_code=303,
    )


@router.get("/analytics", response_class=HTMLResponse)
def admin_analytics_page(
    request: Request,
    branch_id: str = "",
    db: Session = Depends(get_db),
    current_user: User = Depends(ADMIN_ONLY),
):
    branch_scope = _scoped_branch_id(current_user)
    if branch_scope is None and branch_id.strip().isdigit():
        branch_scope = int(branch_id)
    analytics = get_overview_analytics(db, branch_id=branch_scope)
    branches = list_branches(db, active_only=False)
    return render_template(
        request,
        db,
        "admin/analytics.html",
        current_user=current_user,
        analytics=analytics,
        branches=branches,
        selected_branch_id=branch_scope,
    )


@router.get("/audit-logs", response_class=HTMLResponse)
def admin_audit_logs_page(
    request: Request,
    page: int = 1,
    db: Session = Depends(get_db),
    current_user: User = Depends(SUPER_ADMIN_ONLY),
):
    page = max(1, page)
    page_size = 30
    total = int(db.scalar(select(func.count(AuditLog.id))) or 0)
    logs = list(
        db.scalars(
            select(AuditLog)
            .options(joinedload(AuditLog.user))
            .order_by(AuditLog.created_at.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
        .unique()
        .all()
    )
    total_pages = max(1, math.ceil(total / page_size))
    return render_template(
        request,
        db,
        "admin/audit_logs.html",
        current_user=current_user,
        logs=logs,
        total=total,
        page=page,
        total_pages=total_pages,
    )
