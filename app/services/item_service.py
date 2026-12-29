from datetime import date, datetime, timezone
import re
from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.item import Item, ItemStatus, ItemType, ItemVisibility
from app.models.user import User, UserRole
from app.repositories.branch_repository import BranchRepository
from app.repositories.category_repository import CategoryRepository
from app.repositories.item_repository import ItemRepository
from app.services.audit_service import log_action
from app.services.matching_service import find_possible_matches, match_found_item_against_lost
from app.services.notification_service import notify_branch_admins, notify_user

SENSITIVE_CATEGORIES = {
    "Mobile Phone",
    "Electronics",
    "ID Card",
    "Wallet",
    "Jewellery",
}


class ItemError(ValueError):
    """Raised when an item operation violates business rules."""


def generate_item_code(db: Session) -> str:
    """Generate a unique human-readable item code like KMGS-LF-2026-000001."""
    year = datetime.now(timezone.utc).year
    prefix = f"KMGS-LF-{year}-"
    latest_code = db.scalar(
        select(Item.item_code)
        .where(Item.item_code.like(f"{prefix}%"))
        .order_by(Item.id.desc())
        .limit(1)
    )
    next_num = 1
    if latest_code:
        m = re.search(r"(\d+)$", latest_code)
        if m:
            next_num = int(m.group(1)) + 1
    return f"{prefix}{next_num:06d}"


def is_sensitive_category(db: Session, category_name: str) -> bool:
    cat = CategoryRepository(db).get_by_name(category_name)
    if cat is not None:
        return bool(cat.is_sensitive)
    return category_name in SENSITIVE_CATEGORIES


def can_view_full_item(item: Item, viewer: User | None) -> bool:
    if viewer is None:
        return False
    if viewer.id == item.reported_by:
        return True
    if viewer.role in {UserRole.SUPER_ADMIN.value, UserRole.TEACHER.value}:
        return True
    if viewer.role == UserRole.BRANCH_ADMIN.value and viewer.branch_id == item.branch_id:
        return True
    return False


def get_public_item_presentation(item: Item, viewer: User | None = None) -> SimpleNamespace:
    """Return a privacy-safe view of an item for templates and public API responses."""
    full_access = can_view_full_item(item, viewer)
    is_restricted = item.visibility == ItemVisibility.RESTRICTED.value or item.category in SENSITIVE_CATEGORIES

    if full_access or not is_restricted:
        return SimpleNamespace(
            id=item.id,
            item_code=item.item_code,
            type=item.type,
            title=item.title,
            description=item.description,
            category=item.category,
            brand=item.brand,
            color=item.color,
            size=item.size,
            image_path=item.image_path,
            branch=item.branch,
            branch_id=item.branch_id,
            found_location=item.found_location,
            lost_location=item.lost_location,
            lost_date=item.lost_date,
            found_date=item.found_date,
            approximate_time=item.approximate_time,
            additional_details=item.additional_details if full_access else None,
            status=item.status,
            visibility=item.visibility,
            created_at=item.created_at,
            is_redacted=False,
            hide_photo=False,
            returned_to=item.returned_to if full_access else None,
            returned_at=item.returned_at if full_access else None,
        )

    # Redact sensitive identifying details publicly
    if item.category == "Mobile Phone":
        public_title = "Smartphone"
    elif item.category == "ID Card":
        public_title = "Student ID Card"
    elif item.category == "Wallet":
        public_title = "Wallet / Purse"
    elif item.category == "Jewellery":
        public_title = "Personal Jewellery Item"
    else:
        public_title = f"{item.category} Item"

    return SimpleNamespace(
        id=item.id,
        item_code=item.item_code,
        type=item.type,
        title=public_title,
        description=(
            "Sensitive identifying details are hidden for owner protection. "
            "If this belongs to you, submit a claim and answer verification questions."
        ),
        category=item.category,
        brand=None,
        color=item.color if item.category not in {"ID Card", "Wallet"} else None,
        size=None,
        image_path=None,
        branch=item.branch,
        branch_id=item.branch_id,
        found_location="Campus Lost & Found Desk" if item.category == "ID Card" else item.found_location,
        lost_location=item.lost_location,
        lost_date=item.lost_date,
        found_date=item.found_date,
        approximate_time=item.approximate_time,
        additional_details=None,
        status=item.status,
        visibility=item.visibility,
        created_at=item.created_at,
        is_redacted=True,
        hide_photo=True,
        returned_to=None,
        returned_at=None,
    )


def create_lost_item(
    db: Session,
    *,
    reporter: User,
    title: str,
    category: str,
    description: str,
    branch_id: int,
    color: str | None = None,
    brand: str | None = None,
    size: str | None = None,
    lost_location: str | None = None,
    lost_date: date | None = None,
    approximate_time: str | None = None,
    additional_details: str | None = None,
    image_path: str | None = None,
    ip_address: str | None = None,
) -> tuple[Item, list]:
    branch = BranchRepository(db).get_by_id(branch_id)
    if not branch or not branch.is_active:
        raise ItemError("Please select a valid active branch.")

    sensitive = is_sensitive_category(db, category)
    item = Item(
        item_code=generate_item_code(db),
        type=ItemType.LOST.value,
        title=title.strip(),
        description=description.strip(),
        category=category.strip(),
        brand=brand.strip() if brand else None,
        color=color.strip() if color else None,
        size=size.strip() if size else None,
        image_path=image_path,
        reported_by=reporter.id,
        branch_id=branch_id,
        lost_location=lost_location.strip() if lost_location else None,
        lost_date=lost_date or date.today(),
        approximate_time=approximate_time.strip() if approximate_time else None,
        additional_details=additional_details.strip() if additional_details else None,
        status=ItemStatus.PUBLISHED.value,
        visibility=ItemVisibility.RESTRICTED.value if sensitive else ItemVisibility.PUBLIC.value,
    )
    ItemRepository(db).create(item)
    log_action(
        db,
        user_id=reporter.id,
        action="LOST_ITEM_CREATED",
        entity_type="item",
        entity_id=item.id,
        metadata={"item_code": item.item_code, "branch_id": item.branch_id, "category": item.category},
        ip_address=ip_address,
    )

    matches = find_possible_matches(db, item, notify=True)
    db.commit()
    db.refresh(item)
    return item, matches


def create_found_item(
    db: Session,
    *,
    reporter: User,
    title: str,
    category: str,
    description: str,
    branch_id: int,
    color: str | None = None,
    brand: str | None = None,
    size: str | None = None,
    found_location: str | None = None,
    found_date: date | None = None,
    approximate_time: str | None = None,
    additional_details: str | None = None,
    image_path: str | None = None,
    ip_address: str | None = None,
) -> Item:
    branch = BranchRepository(db).get_by_id(branch_id)
    if not branch or not branch.is_active:
        raise ItemError("Please select a valid active branch.")

    sensitive = is_sensitive_category(db, category)
    item = Item(
        item_code=generate_item_code(db),
        type=ItemType.FOUND.value,
        title=title.strip(),
        description=description.strip(),
        category=category.strip(),
        brand=brand.strip() if brand else None,
        color=color.strip() if color else None,
        size=size.strip() if size else None,
        image_path=image_path,
        reported_by=reporter.id,
        branch_id=branch_id,
        found_location=found_location.strip() if found_location else None,
        found_date=found_date or date.today(),
        approximate_time=approximate_time.strip() if approximate_time else None,
        additional_details=additional_details.strip() if additional_details else None,
        status=ItemStatus.PENDING_REVIEW.value,
        visibility=ItemVisibility.RESTRICTED.value if sensitive else ItemVisibility.PUBLIC.value,
    )
    ItemRepository(db).create(item)
    log_action(
        db,
        user_id=reporter.id,
        action="FOUND_ITEM_CREATED",
        entity_type="item",
        entity_id=item.id,
        metadata={"item_code": item.item_code, "branch_id": item.branch_id, "status": item.status},
        ip_address=ip_address,
    )
    notify_branch_admins(
        db,
        branch_id=item.branch_id,
        title="New Found Item Pending Review",
        message=f"'{item.title}' ({item.item_code}) was reported at {branch.short_name} and awaits approval.",
        notification_type="FOUND_PENDING_REVIEW",
        related_item_id=item.id,
    )
    db.commit()
    db.refresh(item)
    return item


def approve_found_item(
    db: Session, *, admin: User, item_id: int, ip_address: str | None = None
) -> tuple[Item, list]:
    repo = ItemRepository(db)
    item = repo.get_by_id(item_id)
    if not item:
        raise ItemError("Item not found.")
    if admin.role == UserRole.BRANCH_ADMIN.value and admin.branch_id != item.branch_id:
        raise ItemError("You can only approve items belonging to your branch.")
    if item.type != ItemType.FOUND.value:
        raise ItemError("Only found items require publication approval.")

    item.status = ItemStatus.PUBLISHED.value
    log_action(
        db,
        user_id=admin.id,
        action="FOUND_ITEM_APPROVED",
        entity_type="item",
        entity_id=item.id,
        metadata={"item_code": item.item_code},
        ip_address=ip_address,
    )
    notify_user(
        db,
        user_id=item.reported_by,
        title="Found Report Approved",
        message=f"Your found item report ({item.item_code}) has been approved and published.",
        notification_type="FOUND_APPROVED",
        related_item_id=item.id,
    )
    matches = match_found_item_against_lost(db, item, notify=True)
    db.commit()
    db.refresh(item)
    return item, matches


def reject_item(
    db: Session, *, admin: User, item_id: int, reason: str | None = None, ip_address: str | None = None
) -> Item:
    repo = ItemRepository(db)
    item = repo.get_by_id(item_id)
    if not item:
        raise ItemError("Item not found.")
    if admin.role == UserRole.BRANCH_ADMIN.value and admin.branch_id != item.branch_id:
        raise ItemError("You can only reject items belonging to your branch.")

    item.status = ItemStatus.REJECTED.value
    if reason:
        item.additional_details = f"{item.additional_details or ''}\n[Rejection note]: {reason.strip()}".strip()

    log_action(
        db,
        user_id=admin.id,
        action="ITEM_REJECTED",
        entity_type="item",
        entity_id=item.id,
        metadata={"item_code": item.item_code, "reason": reason},
        ip_address=ip_address,
    )
    notify_user(
        db,
        user_id=item.reported_by,
        title="Item Report Rejected",
        message=f"Your report ({item.item_code}) was not approved.{f' Note: {reason}' if reason else ''}",
        notification_type="ITEM_REJECTED",
        related_item_id=item.id,
    )
    db.commit()
    db.refresh(item)
    return item


def update_item_lifecycle_status(
    db: Session, *, admin: User, item_id: int, new_status: str, ip_address: str | None = None
) -> Item:
    if new_status not in {ItemStatus.EXPIRED.value, ItemStatus.DISPOSED.value, ItemStatus.PUBLISHED.value}:
        raise ItemError("Unsupported lifecycle transition.")
    repo = ItemRepository(db)
    item = repo.get_by_id(item_id)
    if not item:
        raise ItemError("Item not found.")
    if admin.role == UserRole.BRANCH_ADMIN.value and admin.branch_id != item.branch_id:
        raise ItemError("You can only update items in your branch.")

    item.status = new_status
    log_action(
        db,
        user_id=admin.id,
        action=f"ITEM_MARKED_{new_status}",
        entity_type="item",
        entity_id=item.id,
        metadata={"item_code": item.item_code},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(item)
    return item


def get_public_home_stats(db: Session) -> dict[str, int]:
    total_reported = int(db.scalar(select(func.count(Item.id))) or 0)
    total_returned = int(
        db.scalar(select(func.count(Item.id)).where(Item.status == ItemStatus.RETURNED.value)) or 0
    )
    return {
        "items_reported": total_reported,
        "items_returned": total_returned,
    }
