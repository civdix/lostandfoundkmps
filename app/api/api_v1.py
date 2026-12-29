from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_optional, require_api_roles, require_api_user
from app.core.database import get_db
from app.models.item import ItemStatus, ItemType
from app.models.user import User, UserRole
from app.repositories.item_repository import ItemRepository
from app.schemas.branch import BranchRead
from app.schemas.category import CategoryRead
from app.schemas.item import ItemPublicRead
from app.schemas.notification import NotificationRead
from app.services.analytics_service import get_overview_analytics
from app.services.branch_service import list_branches
from app.services.category_service import list_categories
from app.services.item_service import get_public_item_presentation
from app.services.notification_service import list_user_notifications

router = APIRouter(tags=["API"])


@router.get("/health", tags=["Health"])
def health_check(db: Session = Depends(get_db)):
    """Verify application and database connectivity."""
    db.execute(text("SELECT 1"))
    return {"status": "ok", "service": "kmgs-lost-found"}


@router.get("/api/v1/branches", response_model=list[BranchRead])
def api_list_branches(db: Session = Depends(get_db)):
    return list_branches(db, active_only=True)


@router.get("/api/v1/categories", response_model=list[CategoryRead])
def api_list_categories(db: Session = Depends(get_db)):
    return list_categories(db, active_only=True)


@router.get("/api/v1/items", response_model=list[ItemPublicRead])
def api_search_items(
    q: str | None = None,
    category: str | None = None,
    branch_id: int | None = None,
    limit: int = 20,
    offset: int = 0,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(get_current_user_optional),
):
    limit = min(100, max(1, limit))
    items_raw, _ = ItemRepository(db).search_items(
        keyword=q,
        item_type=ItemType.FOUND.value,
        category=category,
        branch_id=branch_id,
        statuses=[ItemStatus.PUBLISHED.value, ItemStatus.CLAIMED.value, ItemStatus.UNDER_VERIFICATION.value],
        limit=limit,
        offset=max(0, offset),
    )
    results = []
    for item in items_raw:
        redacted = get_public_item_presentation(item, current_user)
        results.append(
            ItemPublicRead(
                id=redacted.id,
                item_code=redacted.item_code,
                type=redacted.type,
                title=redacted.title,
                description=redacted.description,
                category=redacted.category,
                brand=redacted.brand,
                color=redacted.color,
                size=redacted.size,
                image_path=redacted.image_path,
                branch_id=redacted.branch_id,
                found_location=redacted.found_location,
                lost_location=redacted.lost_location,
                lost_date=redacted.lost_date,
                found_date=redacted.found_date,
                status=redacted.status,
                visibility=redacted.visibility,
                created_at=redacted.created_at,
            )
        )
    return results


@router.get("/api/v1/notifications", response_model=list[NotificationRead])
def api_my_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_api_user),
):
    notifs, _ = list_user_notifications(db, current_user.id, limit=30, offset=0)
    return notifs


@router.get("/api/v1/admin/analytics")
def api_admin_analytics(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_api_roles(UserRole.BRANCH_ADMIN.value, UserRole.SUPER_ADMIN.value)),
):
    branch_scope = current_user.branch_id if current_user.role == UserRole.BRANCH_ADMIN.value else None
    if current_user.role == UserRole.BRANCH_ADMIN.value and branch_scope is None:
        raise HTTPException(status_code=403, detail="Branch admin has no assigned branch.")
    return get_overview_analytics(db, branch_id=branch_scope)
