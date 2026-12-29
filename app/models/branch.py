from datetime import datetime, timezone
from pathlib import Path
import re

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

_BRANCH_LOGOS_DIR = Path(__file__).resolve().parent.parent / "static" / "img" / "branches"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Branch(Base):
    """School campus/branch entity (dynamically managed by Super Admin)."""

    __tablename__ = "branches"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    short_name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    location: Mapped[str] = mapped_column(String(120), nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    users = relationship("User", back_populates="branch")
    items = relationship("Item", back_populates="branch")

    @property
    def logo_url(self) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", self.short_name.lower()).strip("-")
        for ext in (".png", ".webp", ".jpg", ".jpeg"):
            if (_BRANCH_LOGOS_DIR / f"{slug}{ext}").exists():
                return f"/static/img/branches/{slug}{ext}"
        return "/static/img/kmgs-emblem.png"

    @property
    def has_custom_logo(self) -> bool:
        return self.logo_url != "/static/img/kmgs-emblem.png"
