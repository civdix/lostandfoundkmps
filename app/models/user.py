import enum
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserRole(str, enum.Enum):
    STUDENT = "STUDENT"
    PARENT = "PARENT"
    TEACHER = "TEACHER"
    BRANCH_ADMIN = "BRANCH_ADMIN"
    SUPER_ADMIN = "SUPER_ADMIN"


class User(Base):
    """User account supporting students, parents, teachers, branch admins, and super admins."""

    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_email", "email"),
        Index("ix_users_admission_no", "admission_no"),
        Index("ix_users_employee_id", "employee_id"),
        Index("ix_users_branch_id", "branch_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    admission_no: Mapped[str | None] = mapped_column(String(60), unique=True, nullable=True)
    employee_id: Mapped[str | None] = mapped_column(String(60), unique=True, nullable=True)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(30), default=UserRole.STUDENT.value, nullable=False)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"), nullable=True)
    class_name: Mapped[str | None] = mapped_column(String(30), nullable=True)
    section: Mapped[str | None] = mapped_column(String(20), nullable=True)
    student_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    branch = relationship("Branch", back_populates="users")
    reported_items = relationship("Item", foreign_keys="Item.reported_by", back_populates="reporter")
    claims = relationship("Claim", foreign_keys="Claim.claimant_id", back_populates="claimant")
    notifications = relationship("Notification", back_populates="user")

    @property
    def login_id(self) -> str:
        """Primary display identifier matching the user's role."""
        if self.role == UserRole.STUDENT.value and self.admission_no:
            return self.admission_no
        if self.role == UserRole.TEACHER.value and self.employee_id:
            return self.employee_id
        return self.admission_no or self.employee_id or self.email or f"user-{self.id}"
