"""SmartMatch rule-based matching service.

Designed as an independent module so it can later be replaced or augmented with
PostgreSQL full-text search, pgvector embeddings, or image similarity models
without altering routes or templates.
"""

from datetime import date
import re
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.item import Item, ItemType
from app.models.match import Match, MatchStatus
from app.repositories.item_repository import ItemRepository
from app.services.notification_service import notify_user

STOP_WORDS = {
    "a", "an", "the", "in", "on", "at", "near", "with", "and", "or", "of",
    "to", "for", "from", "my", "is", "was", "item", "lost", "found",
}

MIN_MATCH_SCORE = 40


def _tokenize(text: str | None) -> set[str]:
    if not text:
        return set()
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if len(w) > 1 and w not in STOP_WORDS}


def compute_match_score(lost_item: Item, found_item: Item) -> tuple[int, list[str]]:
    """Compute a 0-100 rule-based similarity score and human-readable match reasons."""
    score = 0
    reasons: list[str] = []

    # 1. Category (+30)
    if lost_item.category.strip().lower() == found_item.category.strip().lower():
        score += 30
        reasons.append("✓ Same category")

    # 2. Color (+15)
    if lost_item.color and found_item.color:
        lc = lost_item.color.strip().lower()
        fc = found_item.color.strip().lower()
        if lc == fc or lc in fc or fc in lc:
            score += 15
            reasons.append("✓ Same color")

    # 3. Brand (+15)
    if lost_item.brand and found_item.brand:
        lb = lost_item.brand.strip().lower()
        fb = found_item.brand.strip().lower()
        if lb == fb or lb in fb or fb in lb:
            score += 15
            reasons.append("✓ Same brand")

    # 4. Branch (+10)
    if lost_item.branch_id == found_item.branch_id:
        score += 10
        reasons.append("✓ Same branch")
    else:
        reasons.append("△ Different branch")

    # 5. Similar location (+10)
    lost_loc = _tokenize(lost_item.lost_location)
    found_loc = _tokenize(found_item.found_location)
    if lost_loc and found_loc and (lost_loc & found_loc):
        score += 10
        reasons.append("✓ Similar location")

    # 6. Date proximity (+10)
    l_date: date | None = lost_item.lost_date or lost_item.created_at.date()
    f_date: date | None = found_item.found_date or found_item.created_at.date()
    if l_date and f_date:
        delta = abs((f_date - l_date).days)
        if delta <= 1:
            score += 10
            reasons.append("✓ Similar date")
        elif delta <= 4:
            score += 7
            reasons.append("✓ Close date")
        elif delta <= 10:
            score += 4
            reasons.append("✓ Recent date")

    # 7. Title / description token similarity (+10)
    lost_tokens = _tokenize(f"{lost_item.title} {lost_item.description}")
    found_tokens = _tokenize(f"{found_item.title} {found_item.description}")
    overlap = lost_tokens & found_tokens
    if lost_tokens and found_tokens and overlap:
        ratio = len(overlap) / max(1, min(len(lost_tokens), len(found_tokens)))
        pts = min(10, max(3, round(ratio * 10)))
        score += pts
        reasons.append("✓ Description similarity")

    return min(100, score), reasons


def _upsert_match(db: Session, lost_item: Item, found_item: Item, score: int, reasons: list[str]) -> tuple[Match, bool]:
    existing = db.scalar(
        select(Match).where(
            Match.lost_item_id == lost_item.id,
            Match.found_item_id == found_item.id,
        )
    )
    if existing:
        existing.score = score
        existing.matching_reasons = reasons
        return existing, False

    match = Match(
        lost_item_id=lost_item.id,
        found_item_id=found_item.id,
        score=score,
        matching_reasons=reasons,
        status=MatchStatus.NOTIFIED.value,
    )
    db.add(match)
    db.flush()
    return match, True


def find_possible_matches(db: Session, lost_item: Item, *, notify: bool = True) -> list[Match]:
    """Search published found items across ALL KMGS branches and score potential matches."""
    if lost_item.type != ItemType.LOST.value:
        return []

    candidates = ItemRepository(db).list_candidate_found_items()
    scored_matches: list[Match] = []

    for found_item in candidates:
        if found_item.id == lost_item.id:
            continue
        score, reasons = compute_match_score(lost_item, found_item)
        if score >= MIN_MATCH_SCORE:
            match, created = _upsert_match(db, lost_item, found_item, score, reasons)
            scored_matches.append(match)
            if created and notify:
                branch_name = found_item.branch.short_name if found_item.branch else "KMGS Campus"
                notify_user(
                    db,
                    user_id=lost_item.reported_by,
                    title=f"SmartMatch found a {score}% match!",
                    message=(
                        f"A found item matching '{lost_item.title}' was found at {branch_name}. "
                        f"Open the item to verify and submit a claim."
                    ),
                    notification_type="POSSIBLE_MATCH",
                    related_item_id=found_item.id,
                )

    scored_matches.sort(key=lambda m: m.score, reverse=True)
    return scored_matches


def match_found_item_against_lost(db: Session, found_item: Item, *, notify: bool = True) -> list[Match]:
    """When a found item is approved/published, check active lost reports across all branches."""
    if found_item.type != ItemType.FOUND.value:
        return []

    active_lost = ItemRepository(db).list_active_lost_items()
    created_matches: list[Match] = []

    for lost_item in active_lost:
        score, reasons = compute_match_score(lost_item, found_item)
        if score >= MIN_MATCH_SCORE:
            match, created = _upsert_match(db, lost_item, found_item, score, reasons)
            created_matches.append(match)
            if created and notify:
                branch_name = found_item.branch.short_name if found_item.branch else "KMGS Campus"
                notify_user(
                    db,
                    user_id=lost_item.reported_by,
                    title=f"Possible match ({score}%) for your lost item!",
                    message=(
                        f"Good news! A matching item for '{lost_item.title}' was approved at "
                        f"{branch_name}. Check details and claim it if it is yours."
                    ),
                    notification_type="POSSIBLE_MATCH",
                    related_item_id=found_item.id,
                )

    created_matches.sort(key=lambda m: m.score, reverse=True)
    return created_matches


def get_matches_for_user(db: Session, user_id: int) -> list[Match]:
    stmt = (
        select(Match)
        .join(Item, Match.lost_item_id == Item.id)
        .options(
            joinedload(Match.lost_item).joinedload(Item.branch),
            joinedload(Match.found_item).joinedload(Item.branch),
        )
        .where(
            Item.reported_by == user_id,
            Match.status != MatchStatus.DISMISSED.value,
        )
        .order_by(Match.score.desc(), Match.created_at.desc())
    )
    return list(db.scalars(stmt).unique().all())
