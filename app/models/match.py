import enum
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MatchStatus(str, enum.Enum):
    PENDING = "PENDING"
    NOTIFIED = "NOTIFIED"
    DISMISSED = "DISMISSED"
    CONFIRMED = "CONFIRMED"


class Match(Base):
    """SmartMatch pairing between a lost item and a published found item."""

    __tablename__ = "matches"
    __table_args__ = (
        Index("ix_matches_lost_item_id", "lost_item_id"),
        Index("ix_matches_found_item_id", "found_item_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    lost_item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), nullable=False)
    found_item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    matching_reasons: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default=MatchStatus.PENDING.value, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    lost_item = relationship("Item", foreign_keys=[lost_item_id])
    found_item = relationship("Item", foreign_keys=[found_item_id])
