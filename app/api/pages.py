from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import (
    get_current_user_optional,
    render_template,
    require_web_user,
)
from app.core.database import get_db
from app.models.item import ItemStatus, ItemType
from app.models.user import User, UserRole
from app.repositories.claim_repository import ClaimRepository
from app.repositories.item_repository import ItemRepository
from app.services.analytics_service import get_overview_analytics
from app.services.branch_service import list_branches
from app.services.item_service import get_public_home_stats, get_public_item_presentation
from app.services.matching_service import get_matches_for_user
from app.services.notification_service import list_user_notifications

router = APIRouter(tags=["Pages & Dashboards"])


@router.get("/", response_class=HTMLResponse)
def home_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    branches = list_branches(db, active_only=True)
    home_stats = get_public_home_stats(db)
    analytics = get_overview_analytics(db)
    recent_found_raw, _ = ItemRepository(db).search_items(
        item_type=ItemType.FOUND.value,
        statuses=[ItemStatus.PUBLISHED.value, ItemStatus.CLAIMED.value, ItemStatus.UNDER_VERIFICATION.value],
        limit=6,
        offset=0,
    )
    recent_found = [get_public_item_presentation(item, current_user) for item in recent_found_raw]
    return render_template(
        request,
        db,
        "home.html",
        current_user=current_user,
        branches=branches,
        stats={
            "items_reported": home_stats["items_reported"],
            "items_returned": home_stats["items_returned"],
            "branches_count": len(branches),
            "matches_count": analytics["total_matches"],
        },
        recent_found=recent_found,
    )


@router.get("/dashboard", response_class=HTMLResponse)
def role_dashboard(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    if current_user.role in {UserRole.BRANCH_ADMIN.value, UserRole.SUPER_ADMIN.value}:
        return RedirectResponse(url="/admin", status_code=303)

    item_repo = ItemRepository(db)
    claim_repo = ClaimRepository(db)
    notifs, _ = list_user_notifications(db, current_user.id, limit=8, offset=0)

    if current_user.role == UserRole.TEACHER.value:
        recent_items, _ = item_repo.search_items(
            item_type=None,
            branch_id=current_user.branch_id,
            limit=10,
            offset=0,
        )
        pending_items, _ = item_repo.search_items(
            item_type=ItemType.FOUND.value,
            branch_id=current_user.branch_id,
            status=ItemStatus.PENDING_REVIEW.value,
            limit=10,
            offset=0,
        )
        pending_claims, _ = claim_repo.list_claims(
            branch_id=current_user.branch_id,
            status="PENDING",
            limit=10,
            offset=0,
        )
        my_reports, _ = item_repo.search_items(
            item_type=None,
            reported_by=current_user.id,
            limit=10,
            offset=0,
        )
        return render_template(
            request,
            db,
            "dashboard/teacher.html",
            current_user=current_user,
            recent_items=recent_items,
            pending_items=pending_items,
            pending_claims=pending_claims,
            my_reports=my_reports,
            notifications=notifs,
        )

    # STUDENT or PARENT dashboard
    my_lost, _ = item_repo.search_items(
        item_type=ItemType.LOST.value,
        reported_by=current_user.id,
        limit=10,
        offset=0,
    )
    my_found, _ = item_repo.search_items(
        item_type=ItemType.FOUND.value,
        reported_by=current_user.id,
        limit=10,
        offset=0,
    )
    my_claims, _ = claim_repo.list_claims(
        claimant_id=current_user.id,
        limit=10,
        offset=0,
    )
    matches = get_matches_for_user(db, current_user.id)
    return render_template(
        request,
        db,
        "dashboard/student.html",
        current_user=current_user,
        my_lost=my_lost,
        my_found=my_found,
        my_claims=my_claims,
        matches=matches,
        notifications=notifs,
    )
