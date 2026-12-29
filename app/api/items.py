from datetime import date
import math
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_ip,
    get_current_user_optional,
    render_template,
    require_web_user,
    verify_csrf_from_value,
)
from app.core.database import get_db
from app.core.storage import StorageValidationError, storage_backend
from app.models.item import ItemStatus, ItemType
from app.models.user import User, UserRole
from app.repositories.item_repository import ItemRepository
from app.services.branch_service import list_branches
from app.services.category_service import list_categories
from app.services.item_service import (
    ItemError,
    can_view_full_item,
    create_found_item,
    create_lost_item,
    get_public_item_presentation,
)
from app.services.matching_service import get_matches_for_user
from app.services.qr_service import generate_qr_png_bytes

router = APIRouter(prefix="/items", tags=["Items"])

PAGE_SIZE = 12


def _parse_date(value: str | None) -> date | None:
    if not value or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _resolve_item(repo: ItemRepository, item_ref: str):
    if item_ref.isdigit():
        return repo.get_by_id(int(item_ref))
    return repo.get_by_code(item_ref)


@router.get("", response_class=HTMLResponse)
def search_items_page(
    request: Request,
    q: str = "",
    category: str = "",
    branch_id: str = "",
    color: str = "",
    brand: str = "",
    status: str = "",
    date_from: str = "",
    date_to: str = "",
    sort: str = "newest",
    page: int = 1,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    page = max(1, page)
    parsed_branch = int(branch_id) if branch_id.strip().isdigit() else None
    parsed_from = _parse_date(date_from)
    parsed_to = _parse_date(date_to)

    allowed_public_statuses = [
        ItemStatus.PUBLISHED.value,
        ItemStatus.CLAIMED.value,
        ItemStatus.UNDER_VERIFICATION.value,
        ItemStatus.READY_FOR_COLLECTION.value,
    ]
    filter_status = status.strip().upper() if status.strip() in allowed_public_statuses else None

    items_raw, total = ItemRepository(db).search_items(
        keyword=q or None,
        item_type=ItemType.FOUND.value,
        category=category or None,
        branch_id=parsed_branch,
        color=color or None,
        brand=brand or None,
        status=filter_status,
        statuses=None if filter_status else allowed_public_statuses,
        date_from=parsed_from,
        date_to=parsed_to,
        sort=sort,
        limit=PAGE_SIZE,
        offset=(page - 1) * PAGE_SIZE,
    )

    items = [get_public_item_presentation(item, current_user) for item in items_raw]
    total_pages = max(1, math.ceil(total / PAGE_SIZE))
    branches = list_branches(db, active_only=True)
    categories = list_categories(db, active_only=True)

    return render_template(
        request,
        db,
        "items/list.html",
        current_user=current_user,
        items=items,
        total=total,
        page=page,
        total_pages=total_pages,
        branches=branches,
        categories=categories,
        filters={
            "q": q,
            "category": category,
            "branch_id": parsed_branch,
            "color": color,
            "brand": brand,
            "status": status,
            "date_from": date_from,
            "date_to": date_to,
            "sort": sort,
        },
    )


@router.get("/my", response_class=HTMLResponse)
def my_items_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    lost_items, _ = ItemRepository(db).search_items(
        item_type=ItemType.LOST.value,
        reported_by=current_user.id,
        limit=50,
        offset=0,
    )
    found_items, _ = ItemRepository(db).search_items(
        item_type=ItemType.FOUND.value,
        reported_by=current_user.id,
        limit=50,
        offset=0,
    )
    matches = get_matches_for_user(db, current_user.id)
    return render_template(
        request,
        db,
        "items/my_items.html",
        current_user=current_user,
        lost_items=lost_items,
        found_items=found_items,
        matches=matches,
    )


@router.get("/report/lost", response_class=HTMLResponse)
def report_lost_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    branches = list_branches(db, active_only=True)
    categories = list_categories(db, active_only=True)
    return render_template(
        request,
        db,
        "items/report_lost.html",
        current_user=current_user,
        branches=branches,
        categories=categories,
        today_str=date.today().isoformat(),
    )


@router.post("/report/lost")
def report_lost_submit(
    request: Request,
    title: str = Form(...),
    category: str = Form(...),
    description: str = Form(...),
    branch_id: int = Form(...),
    color: str = Form(""),
    brand: str = Form(""),
    size: str = Form(""),
    lost_location: str = Form(""),
    lost_date: str = Form(""),
    approximate_time: str = Form(""),
    additional_details: str = Form(""),
    photo: UploadFile | None = File(default=None),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    verify_csrf_from_value(request, csrf_token)
    image_path: str | None = None
    if photo and photo.filename:
        try:
            image_path = storage_backend.save_image(photo, subfolder="items")
        except StorageValidationError as exc:
            branches = list_branches(db, active_only=True)
            categories = list_categories(db, active_only=True)
            return render_template(
                request,
                db,
                "items/report_lost.html",
                current_user=current_user,
                status_code=400,
                branches=branches,
                categories=categories,
                today_str=date.today().isoformat(),
                error=str(exc),
            )

    try:
        item, matches = create_lost_item(
            db,
            reporter=current_user,
            title=title,
            category=category,
            description=description,
            branch_id=branch_id,
            color=color or None,
            brand=brand or None,
            size=size or None,
            lost_location=lost_location or None,
            lost_date=_parse_date(lost_date),
            approximate_time=approximate_time or None,
            additional_details=additional_details or None,
            image_path=image_path,
            ip_address=get_client_ip(request),
        )
    except ItemError as exc:
        if image_path:
            storage_backend.delete_file(image_path)
        branches = list_branches(db, active_only=True)
        categories = list_categories(db, active_only=True)
        return render_template(
            request,
            db,
            "items/report_lost.html",
            current_user=current_user,
            status_code=400,
            branches=branches,
            categories=categories,
            today_str=date.today().isoformat(),
            error=str(exc),
        )

    msg = f"Lost item reported ({item.item_code})."
    if matches:
        msg += f" SmartMatch found {len(matches)} possible match(es) across KMGS campuses!"
    return RedirectResponse(url=f"/items/{item.item_code}?success=" + quote(msg), status_code=303)


@router.get("/report/found", response_class=HTMLResponse)
def report_found_page(
    request: Request,
    branch_id: str = "",
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    branches = list_branches(db, active_only=True)
    categories = list_categories(db, active_only=True)
    preselected_branch = int(branch_id) if branch_id.strip().isdigit() else current_user.branch_id
    return render_template(
        request,
        db,
        "items/report_found.html",
        current_user=current_user,
        branches=branches,
        categories=categories,
        preselected_branch=preselected_branch,
        today_str=date.today().isoformat(),
    )


@router.post("/report/found")
def report_found_submit(
    request: Request,
    title: str = Form(...),
    category: str = Form(...),
    description: str = Form(...),
    branch_id: int = Form(...),
    color: str = Form(""),
    brand: str = Form(""),
    size: str = Form(""),
    found_location: str = Form(""),
    found_date: str = Form(""),
    approximate_time: str = Form(""),
    additional_details: str = Form(""),
    photo: UploadFile | None = File(default=None),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    verify_csrf_from_value(request, csrf_token)
    image_path: str | None = None
    if photo and photo.filename:
        try:
            image_path = storage_backend.save_image(photo, subfolder="items")
        except StorageValidationError as exc:
            branches = list_branches(db, active_only=True)
            categories = list_categories(db, active_only=True)
            return render_template(
                request,
                db,
                "items/report_found.html",
                current_user=current_user,
                status_code=400,
                branches=branches,
                categories=categories,
                preselected_branch=branch_id,
                today_str=date.today().isoformat(),
                error=str(exc),
            )

    try:
        item = create_found_item(
            db,
            reporter=current_user,
            title=title,
            category=category,
            description=description,
            branch_id=branch_id,
            color=color or None,
            brand=brand or None,
            size=size or None,
            found_location=found_location or None,
            found_date=_parse_date(found_date),
            approximate_time=approximate_time or None,
            additional_details=additional_details or None,
            image_path=image_path,
            ip_address=get_client_ip(request),
        )
    except ItemError as exc:
        if image_path:
            storage_backend.delete_file(image_path)
        branches = list_branches(db, active_only=True)
        categories = list_categories(db, active_only=True)
        return render_template(
            request,
            db,
            "items/report_found.html",
            current_user=current_user,
            status_code=400,
            branches=branches,
            categories=categories,
            preselected_branch=branch_id,
            today_str=date.today().isoformat(),
            error=str(exc),
        )

    msg = f"Found item submitted ({item.item_code}). It is now pending verification by a Branch Admin."
    return RedirectResponse(url=f"/items/{item.item_code}?success=" + quote(msg), status_code=303)


@router.get("/{item_ref}", response_class=HTMLResponse)
def item_detail_page(
    item_ref: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    repo = ItemRepository(db)
    item = _resolve_item(repo, item_ref)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")

    # Do not expose PENDING_REVIEW or REJECTED found items publicly to non-staff/non-reporters
    full_access = can_view_full_item(item, current_user)
    if item.status in {ItemStatus.PENDING_REVIEW.value, ItemStatus.REJECTED.value, ItemStatus.DRAFT.value}:
        if not full_access:
            raise HTTPException(status_code=404, detail="Item is not publicly available.")

    view_item = get_public_item_presentation(item, current_user)
    can_claim = (
        item.type == ItemType.FOUND.value
        and item.status in {ItemStatus.PUBLISHED.value, ItemStatus.CLAIMED.value, ItemStatus.UNDER_VERIFICATION.value}
    )
    can_manage = bool(
        current_user
        and (
            current_user.role == UserRole.SUPER_ADMIN.value
            or (current_user.role == UserRole.BRANCH_ADMIN.value and current_user.branch_id == item.branch_id)
            or current_user.role == UserRole.TEACHER.value
        )
    )
    return render_template(
        request,
        db,
        "items/detail.html",
        current_user=current_user,
        item=view_item,
        raw_item=item,
        full_access=full_access,
        can_claim=can_claim,
        can_manage=can_manage,
    )


@router.get("/{item_ref}/qr")
def item_qr_image(
    item_ref: str,
    request: Request,
    db: Session = Depends(get_db),
):
    item = _resolve_item(ItemRepository(db), item_ref)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    base_url = str(request.base_url).rstrip("/")
    png_bytes = generate_qr_png_bytes(f"/items/{item.item_code}", base_url=base_url)
    return Response(content=png_bytes, media_type="image/png")


@router.get("/{item_ref}/sticker", response_class=HTMLResponse)
def item_qr_sticker_page(
    item_ref: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    item = _resolve_item(ItemRepository(db), item_ref)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    if not can_view_full_item(item, current_user):
        raise HTTPException(status_code=403, detail="Only staff, admins, or the reporter can print item stickers.")
    return render_template(
        request,
        db,
        "items/sticker.html",
        current_user=current_user,
        item=item,
    )
