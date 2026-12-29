from datetime import date
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.item import Item, ItemStatus, ItemType


class ItemRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, item_id: int) -> Item | None:
        stmt = (
            select(Item)
            .options(joinedload(Item.branch), joinedload(Item.reporter), joinedload(Item.returned_by_user))
            .where(Item.id == item_id)
        )
        return self.db.scalar(stmt)

    def get_by_code(self, item_code: str) -> Item | None:
        stmt = (
            select(Item)
            .options(joinedload(Item.branch), joinedload(Item.reporter), joinedload(Item.returned_by_user))
            .where(func.upper(Item.item_code) == item_code.strip().upper())
        )
        return self.db.scalar(stmt)

    def search_items(
        self,
        *,
        keyword: str | None = None,
        item_type: str | None = ItemType.FOUND.value,
        category: str | None = None,
        branch_id: int | None = None,
        color: str | None = None,
        brand: str | None = None,
        status: str | None = None,
        statuses: list[str] | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        reported_by: int | None = None,
        sort: str = "newest",
        limit: int = 12,
        offset: int = 0,
    ) -> tuple[list[Item], int]:
        stmt = select(Item).options(joinedload(Item.branch), joinedload(Item.reporter))
        count_stmt = select(func.count(Item.id))

        filters = []
        if item_type:
            filters.append(Item.type == item_type)
        if category:
            filters.append(Item.category == category)
        if branch_id is not None:
            filters.append(Item.branch_id == branch_id)
        if color:
            filters.append(Item.color.ilike(f"%{color.strip()}%"))
        if brand:
            filters.append(Item.brand.ilike(f"%{brand.strip()}%"))
        if status:
            filters.append(Item.status == status)
        elif statuses:
            filters.append(Item.status.in_(statuses))
        if reported_by is not None:
            filters.append(Item.reported_by == reported_by)

        if date_from:
            filters.append(
                or_(
                    and_(Item.found_date.is_not(None), Item.found_date >= date_from),
                    and_(Item.lost_date.is_not(None), Item.lost_date >= date_from),
                )
            )
        if date_to:
            filters.append(
                or_(
                    and_(Item.found_date.is_not(None), Item.found_date <= date_to),
                    and_(Item.lost_date.is_not(None), Item.lost_date <= date_to),
                )
            )

        if keyword and keyword.strip():
            tokens = [t for t in keyword.strip().split() if t]
            for token in tokens:
                pattern = f"%{token}%"
                filters.append(
                    or_(
                        Item.title.ilike(pattern),
                        Item.description.ilike(pattern),
                        Item.category.ilike(pattern),
                        Item.brand.ilike(pattern),
                        Item.color.ilike(pattern),
                        Item.found_location.ilike(pattern),
                        Item.lost_location.ilike(pattern),
                        Item.item_code.ilike(pattern),
                    )
                )

        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        if sort == "oldest":
            stmt = stmt.order_by(Item.created_at.asc())
        elif sort == "relevant" and keyword and keyword.strip():
            first_tok = f"%{keyword.strip().split()[0]}%"
            stmt = stmt.order_by(
                Item.title.ilike(first_tok).desc(),
                Item.brand.ilike(first_tok).desc(),
                Item.created_at.desc(),
            )
        else:
            stmt = stmt.order_by(Item.created_at.desc())

        stmt = stmt.limit(limit).offset(offset)
        items = list(self.db.scalars(stmt).unique().all())
        total = int(self.db.scalar(count_stmt) or 0)
        return items, total

    def list_candidate_found_items(self) -> list[Item]:
        stmt = (
            select(Item)
            .options(joinedload(Item.branch))
            .where(
                Item.type == ItemType.FOUND.value,
                Item.status.in_([
                    ItemStatus.PUBLISHED.value,
                    ItemStatus.CLAIMED.value,
                    ItemStatus.UNDER_VERIFICATION.value,
                ]),
            )
            .order_by(Item.created_at.desc())
        )
        return list(self.db.scalars(stmt).unique().all())

    def list_active_lost_items(self) -> list[Item]:
        stmt = (
            select(Item)
            .options(joinedload(Item.branch))
            .where(
                Item.type == ItemType.LOST.value,
                Item.status.in_([
                    ItemStatus.PUBLISHED.value,
                    ItemStatus.CLAIMED.value,
                ]),
            )
            .order_by(Item.created_at.desc())
        )
        return list(self.db.scalars(stmt).unique().all())

    def create(self, item: Item) -> Item:
        self.db.add(item)
        self.db.flush()
        return item
