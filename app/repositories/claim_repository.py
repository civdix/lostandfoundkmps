from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.claim import Claim
from app.models.item import Item


class ClaimRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, claim_id: int) -> Claim | None:
        stmt = (
            select(Claim)
            .options(
                joinedload(Claim.item).joinedload(Item.branch),
                joinedload(Claim.claimant),
                joinedload(Claim.reviewer),
            )
            .where(Claim.id == claim_id)
        )
        return self.db.scalar(stmt)

    def list_claims(
        self,
        *,
        claimant_id: int | None = None,
        branch_id: int | None = None,
        status: str | None = None,
        item_id: int | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[Claim], int]:
        stmt = select(Claim).options(
            joinedload(Claim.item).joinedload(Item.branch),
            joinedload(Claim.claimant),
            joinedload(Claim.reviewer),
        )
        count_stmt = select(func.count(Claim.id))

        if branch_id is not None:
            stmt = stmt.join(Claim.item).where(Item.branch_id == branch_id)
            count_stmt = count_stmt.join(Claim.item).where(Item.branch_id == branch_id)

        if claimant_id is not None:
            stmt = stmt.where(Claim.claimant_id == claimant_id)
            count_stmt = count_stmt.where(Claim.claimant_id == claimant_id)

        if status:
            stmt = stmt.where(Claim.status == status)
            count_stmt = count_stmt.where(Claim.status == status)

        if item_id is not None:
            stmt = stmt.where(Claim.item_id == item_id)
            count_stmt = count_stmt.where(Claim.item_id == item_id)

        stmt = stmt.order_by(Claim.created_at.desc()).limit(limit).offset(offset)
        items = list(self.db.scalars(stmt).unique().all())
        total = int(self.db.scalar(count_stmt) or 0)
        return items, total

    def has_active_claim_by_user(self, item_id: int, claimant_id: int) -> bool:
        stmt = select(func.count(Claim.id)).where(
            Claim.item_id == item_id,
            Claim.claimant_id == claimant_id,
            Claim.status.in_(["PENDING", "UNDER_REVIEW", "MORE_INFO_REQUESTED", "APPROVED"]),
        )
        return (self.db.scalar(stmt) or 0) > 0

    def create(self, claim: Claim) -> Claim:
        self.db.add(claim)
        self.db.flush()
        return claim
