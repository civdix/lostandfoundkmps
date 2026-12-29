import enum
from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ItemType(str, enum.Enum):
    LOST = "LOST"
    FOUND = "FOUND"


class ItemStatus(str, enum.Enum):
    DRAFT = "DRAFT"
    PENDING_REVIEW = "PENDING_REVIEW"
    PUBLISHED = "PUBLISHED"
    CLAIMED = "CLAIMED"
    UNDER_VERIFICATION = "UNDER_VERIFICATION"
    READY_FOR_COLLECTION = "READY_FOR_COLLECTION"
    RETURNED = "RETURNED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    DISPOSED = "DISPOSED"


class ItemVisibility(str, enum.Enum):
    PUBLIC = "PUBLIC"
    RESTRICTED = "RESTRICTED"
    PRIVATE = "PRIVATE"


class Item(Base):
    """Lost or Found item report with full lifecycle and privacy visibility."""

    __tablename__ = "items"
    __table_args__ = (
        Index("ix_items_type", "type"),
        Index("ix_items_status", "status"),
        Index("ix_items_branch_id", "branch_id"),
        Index("ix_items_category", "category"),
        Index("ix_items_created_at", "created_at"),
        Index("ix_items_lost_date", "lost_date"),
        Index("ix_items_found_date", "found_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    item_code: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    subcategory: Mapped[str | None] = mapped_column(String(100), nullable=True)
    brand: Mapped[str | None] = mapped_column(String(100), nullable=True)
    color: Mapped[str | None] = mapped_column(String(60), nullable=True)
    size: Mapped[str | None] = mapped_column(String(60), nullable=True)
    image_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reported_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), nullable=False)
    found_location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    lost_location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    lost_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    found_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    approximate_time: Mapped[str | None] = mapped_column(String(60), nullable=True)
    additional_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default=ItemStatus.PUBLISHED.value, nullable=False)
    visibility: Mapped[str] = mapped_column(String(24), default=ItemVisibility.PUBLIC.value, nullable=False)

    # Physical handover tracking
    returned_to: Mapped[str | None] = mapped_column(String(160), nullable=True)
    returned_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    handover_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    branch = relationship("Branch", back_populates="items")
    reporter = relationship("User", foreign_keys=[reported_by], back_populates="reported_items")
    returned_by_user = relationship("User", foreign_keys=[returned_by])
    claims = relationship("Claim", back_populates="item")
