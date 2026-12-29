from sqlalchemy.orm import Session

from app.models.branch import Branch
from app.models.user import User
from app.repositories.branch_repository import BranchRepository
from app.services.audit_service import log_action


class BranchError(ValueError):
    """Raised when a branch operation violates business rules."""


def list_branches(db: Session, *, active_only: bool = True) -> list[Branch]:
    return BranchRepository(db).list_branches(active_only=active_only)


def create_branch(
    db: Session,
    *,
    actor: User,
    name: str,
    short_name: str,
    location: str,
    address: str | None = None,
    contact_email: str | None = None,
    contact_phone: str | None = None,
    ip_address: str | None = None,
) -> Branch:
    repo = BranchRepository(db)
    if repo.get_by_name(name):
        raise BranchError("A branch with this name already exists.")

    branch = Branch(
        name=name.strip(),
        short_name=short_name.strip(),
        location=location.strip(),
        address=address.strip() if address else None,
        contact_email=contact_email.strip() if contact_email else None,
        contact_phone=contact_phone.strip() if contact_phone else None,
        is_active=True,
    )
    repo.create(branch)
    log_action(
        db,
        user_id=actor.id,
        action="BRANCH_CREATED",
        entity_type="branch",
        entity_id=branch.id,
        metadata={"name": branch.name, "short_name": branch.short_name},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(branch)
    return branch


def update_branch(
    db: Session,
    *,
    actor: User,
    branch_id: int,
    name: str,
    short_name: str,
    location: str,
    address: str | None = None,
    contact_email: str | None = None,
    contact_phone: str | None = None,
    ip_address: str | None = None,
) -> Branch:
    repo = BranchRepository(db)
    branch = repo.get_by_id(branch_id)
    if not branch:
        raise BranchError("Branch not found.")

    branch.name = name.strip()
    branch.short_name = short_name.strip()
    branch.location = location.strip()
    branch.address = address.strip() if address else None
    branch.contact_email = contact_email.strip() if contact_email else None
    branch.contact_phone = contact_phone.strip() if contact_phone else None

    log_action(
        db,
        user_id=actor.id,
        action="BRANCH_UPDATED",
        entity_type="branch",
        entity_id=branch.id,
        metadata={"name": branch.name, "short_name": branch.short_name},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(branch)
    return branch


def set_branch_active(
    db: Session,
    *,
    actor: User,
    branch_id: int,
    is_active: bool,
    ip_address: str | None = None,
) -> Branch:
    repo = BranchRepository(db)
    branch = repo.get_by_id(branch_id)
    if not branch:
        raise BranchError("Branch not found.")

    branch.is_active = is_active
    log_action(
        db,
        user_id=actor.id,
        action="BRANCH_REACTIVATED" if is_active else "BRANCH_DEACTIVATED",
        entity_type="branch",
        entity_id=branch.id,
        metadata={"name": branch.name, "is_active": is_active},
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(branch)
    return branch
