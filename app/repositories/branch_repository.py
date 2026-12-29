from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.branch import Branch
from app.models.item import Item
from app.models.user import User


class BranchRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, branch_id: int) -> Branch | None:
        return self.db.get(Branch, branch_id)

    def get_by_name(self, name: str) -> Branch | None:
        stmt = select(Branch).where(func.lower(Branch.name) == name.strip().lower())
        return self.db.scalar(stmt)

    def list_branches(self, *, active_only: bool = True) -> list[Branch]:
        stmt = select(Branch)
        if active_only:
            stmt = stmt.where(Branch.is_active.is_(True))
        stmt = stmt.order_by(Branch.name.asc())
        return list(self.db.scalars(stmt).all())

    def has_historical_records(self, branch_id: int) -> bool:
        item_count = self.db.scalar(select(func.count(Item.id)).where(Item.branch_id == branch_id)) or 0
        user_count = self.db.scalar(select(func.count(User.id)).where(User.branch_id == branch_id)) or 0
        return (item_count + user_count) > 0

    def create(self, branch: Branch) -> Branch:
        self.db.add(branch)
        self.db.flush()
        return branch
