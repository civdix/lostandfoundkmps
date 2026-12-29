from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.user import User
from app.repositories.category_repository import CategoryRepository
from app.services.audit_service import log_action


class CategoryError(ValueError):
    """Raised when a category operation fails validation."""


def list_categories(db: Session, *, active_only: bool = True) -> list[Category]:
    return CategoryRepository(db).list_categories(active_only=active_only)


def create_category(
    db: Session,
    *,
    actor: User,
    name: str,
    description: str | None = None,
    is_sensitive: bool = False,
    ip_address: str | None = None,
) -> Category:
    repo = CategoryRepository(db)
    if repo.get_by_name(name):
        raise CategoryError("A category with this name already exists.")

    cat = Category(
        name=name.strip(),
        description=description.strip() if description else None,
        is_sensitive=is_sensitive,
        is_active=True,
    )
    repo.create(cat)
    log_action(
        db,
        user_id=actor.id,
        action="CATEGORY_CREATED",
        entity_type="category",
        entity_id=cat.id,
        metadata={"name": cat.name, "is_sensitive": is_sensitive},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(cat)
    return cat


def toggle_category(
    db: Session, *, actor: User, category_id: int, ip_address: str | None = None
) -> Category:
    repo = CategoryRepository(db)
    cat = repo.get_by_id(category_id)
    if not cat:
        raise CategoryError("Category not found.")
    cat.is_active = not cat.is_active
    log_action(
        db,
        user_id=actor.id,
        action="CATEGORY_TOGGLED",
        entity_type="category",
        entity_id=cat.id,
        metadata={"name": cat.name, "is_active": cat.is_active},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(cat)
    return cat
