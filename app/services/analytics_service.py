from collections import Counter
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.branch import Branch
from app.models.claim import Claim, ClaimStatus
from app.models.item import Item, ItemStatus, ItemType
from app.models.match import Match
from app.models.user import User


def get_overview_analytics(db: Session, *, branch_id: int | None = None) -> dict:
    """Compute organization-wide or branch-scoped Lost & Found metrics."""
    item_stmt = select(Item).options(joinedload(Item.branch))
    claim_stmt = select(Claim).join(Claim.item)

    if branch_id is not None:
        item_stmt = item_stmt.where(Item.branch_id == branch_id)
        claim_stmt = claim_stmt.where(Item.branch_id == branch_id)

    items = list(db.scalars(item_stmt).unique().all())
    claims = list(db.scalars(claim_stmt).all())

    total_lost = sum(1 for i in items if i.type == ItemType.LOST.value)
    total_found = sum(1 for i in items if i.type == ItemType.FOUND.value)
    pending_review = sum(1 for i in items if i.status == ItemStatus.PENDING_REVIEW.value)
    returned_count = sum(1 for i in items if i.status == ItemStatus.RETURNED.value)
    ready_collection = sum(1 for i in items if i.status == ItemStatus.READY_FOR_COLLECTION.value)
    unclaimed_found = sum(
        1
        for i in items
        if i.type == ItemType.FOUND.value
        and i.status in {ItemStatus.PUBLISHED.value, ItemStatus.EXPIRED.value}
    )

    pending_claims = sum(
        1
        for c in claims
        if c.status in {
            ClaimStatus.PENDING.value,
            ClaimStatus.UNDER_REVIEW.value,
            ClaimStatus.MORE_INFO_REQUESTED.value,
        }
    )
    reviewed_claims = [
        c for c in claims if c.status in {ClaimStatus.APPROVED.value, ClaimStatus.REJECTED.value}
    ]
    approved_claims = sum(1 for c in reviewed_claims if c.status == ClaimStatus.APPROVED.value)
    claim_approval_rate = round((approved_claims / len(reviewed_claims)) * 100, 1) if reviewed_claims else 0.0

    # Return rate across published/claimed/returned found items
    found_eligible = sum(
        1
        for i in items
        if i.type == ItemType.FOUND.value
        and i.status not in {ItemStatus.PENDING_REVIEW.value, ItemStatus.REJECTED.value, ItemStatus.DRAFT.value}
    )
    return_rate = round((returned_count / found_eligible) * 100, 1) if found_eligible else 0.0

    # Average time to return (in days)
    return_durations: list[float] = []
    for i in items:
        if i.status == ItemStatus.RETURNED.value and i.returned_at and i.created_at:
            delta_days = max(0.0, (i.returned_at - i.created_at).total_seconds() / 86400.0)
            return_durations.append(delta_days)
    avg_return_days = round(sum(return_durations) / len(return_durations), 1) if return_durations else 0.0

    # Top categories
    category_counts = Counter(i.category for i in items)
    top_categories = category_counts.most_common(6)

    # Top locations
    location_values = []
    for i in items:
        loc = i.found_location or i.lost_location
        if loc:
            location_values.append(loc.strip())
    top_locations = Counter(location_values).most_common(6)

    # Monthly reports (YYYY-MM)
    monthly_counts: dict[str, dict[str, int]] = {}
    for i in items:
        ym = i.created_at.strftime("%Y-%m")
        bucket = monthly_counts.setdefault(ym, {"lost": 0, "found": 0, "returned": 0})
        if i.type == ItemType.LOST.value:
            bucket["lost"] += 1
        else:
            bucket["found"] += 1
        if i.status == ItemStatus.RETURNED.value:
            bucket["returned"] += 1
    monthly_series = [
        {"month": k, **v, "total": v["lost"] + v["found"]}
        for k, v in sorted(monthly_counts.items())[-6:]
    ]

    # Branch comparison (all active branches or filtered branch)
    branches = list(db.scalars(select(Branch).order_by(Branch.name.asc())).all())
    branch_rows = []
    for b in branches:
        if branch_id is not None and b.id != branch_id:
            continue
        b_items = [i for i in items if i.branch_id == b.id]
        b_lost = sum(1 for i in b_items if i.type == ItemType.LOST.value)
        b_found = sum(1 for i in b_items if i.type == ItemType.FOUND.value)
        b_ret = sum(1 for i in b_items if i.status == ItemStatus.RETURNED.value)
        b_pend = sum(1 for i in b_items if i.status == ItemStatus.PENDING_REVIEW.value)
        b_rate = round((b_ret / b_found) * 100, 1) if b_found else 0.0
        branch_rows.append(
            {
                "id": b.id,
                "name": b.name,
                "short_name": b.short_name,
                "is_active": b.is_active,
                "lost": b_lost,
                "found": b_found,
                "returned": b_ret,
                "pending_review": b_pend,
                "return_rate": b_rate,
            }
        )

    total_branches = int(db.scalar(select(func.count(Branch.id)).where(Branch.is_active.is_(True))) or 0)
    total_users = int(
        db.scalar(
            select(func.count(User.id)).where(User.branch_id == branch_id)
            if branch_id is not None
            else select(func.count(User.id))
        )
        or 0
    )
    total_matches = int(db.scalar(select(func.count(Match.id))) or 0)

    return {
        "total_branches": total_branches,
        "total_users": total_users,
        "total_lost": total_lost,
        "total_found": total_found,
        "pending_review": pending_review,
        "pending_claims": pending_claims,
        "ready_collection": ready_collection,
        "returned_count": returned_count,
        "unclaimed_found": unclaimed_found,
        "return_rate": return_rate,
        "claim_approval_rate": claim_approval_rate,
        "avg_return_days": avg_return_days,
        "total_matches": total_matches,
        "top_categories": top_categories,
        "top_locations": top_locations,
        "monthly_series": monthly_series,
        "branch_rows": branch_rows,
    }
