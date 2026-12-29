from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.user import User


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: int) -> User | None:
        stmt = select(User).options(joinedload(User.branch)).where(User.id == user_id)
        return self.db.scalar(stmt)

    def get_by_email(self, email: str) -> User | None:
        cleaned = (email or "").strip().lower()
        if not cleaned:
            return None
        stmt = select(User).options(joinedload(User.branch)).where(func.lower(User.email) == cleaned)
        return self.db.scalar(stmt)

    def get_by_admission_no(self, admission_no: str) -> User | None:
        cleaned = (admission_no or "").strip().lower()
        if not cleaned:
            return None
        stmt = select(User).options(joinedload(User.branch)).where(func.lower(User.admission_no) == cleaned)
        return self.db.scalar(stmt)

    def get_by_employee_id(self, employee_id: str) -> User | None:
        cleaned = (employee_id or "").strip().lower()
        if not cleaned:
            return None
        stmt = select(User).options(joinedload(User.branch)).where(func.lower(User.employee_id) == cleaned)
        return self.db.scalar(stmt)

    def get_by_identifier(self, identifier: str) -> User | None:
        cleaned = (identifier or "").strip().lower()
        if not cleaned:
            return None
        stmt = (
            select(User)
            .options(joinedload(User.branch))
            .where(
                or_(
                    func.lower(User.admission_no) == cleaned,
                    func.lower(User.employee_id) == cleaned,
                    func.lower(User.email) == cleaned,
                )
            )
        )
        return self.db.scalar(stmt)

    def list_users(
        self,
        *,
        branch_id: int | None = None,
        role: str | None = None,
        search: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[User], int]:
        stmt = select(User).options(joinedload(User.branch))
        count_stmt = select(func.count(User.id))

        if branch_id is not None:
            stmt = stmt.where(User.branch_id == branch_id)
            count_stmt = count_stmt.where(User.branch_id == branch_id)
        if role:
            stmt = stmt.where(User.role == role)
            count_stmt = count_stmt.where(User.role == role)
        if search:
            term = f"%{search.strip()}%"
            cond = (
                User.full_name.ilike(term)
                | User.email.ilike(term)
                | User.admission_no.ilike(term)
                | User.employee_id.ilike(term)
            )
            stmt = stmt.where(cond)
            count_stmt = count_stmt.where(cond)

        stmt = stmt.order_by(User.created_at.desc()).limit(limit).offset(offset)
        items = list(self.db.scalars(stmt).unique().all())
        total = int(self.db.scalar(count_stmt) or 0)
        return items, total

    def create(self, user: User) -> User:
        self.db.add(user)
        self.db.flush()
        return user
