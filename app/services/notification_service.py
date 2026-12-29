from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.notification import Notification
from app.models.user import User, UserRole


def notify_user(
    db: Session,
    *,
    user_id: int,
    title: str,
    message: str,
    notification_type: str,
    related_item_id: int | None = None,
    related_claim_id: int | None = None,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        title=title,
        message=message,
        notification_type=notification_type,
        related_item_id=related_item_id,
        related_claim_id=related_claim_id,
    )
    db.add(notif)
    db.flush()
    return notif


def notify_branch_admins(
    db: Session,
    *,
    branch_id: int,
    title: str,
    message: str,
    notification_type: str,
    related_item_id: int | None = None,
    related_claim_id: int | None = None,
) -> list[Notification]:
    stmt = select(User).where(
        User.is_active.is_(True),
        (
            ((User.role == UserRole.BRANCH_ADMIN.value) & (User.branch_id == branch_id))
            | (User.role == UserRole.SUPER_ADMIN.value)
        ),
    )
    admins = list(db.scalars(stmt).all())
    created: list[Notification] = []
    for admin in admins:
        created.append(
            notify_user(
                db,
                user_id=admin.id,
                title=title,
                message=message,
                notification_type=notification_type,
                related_item_id=related_item_id,
                related_claim_id=related_claim_id,
            )
        )
    return created


def list_user_notifications(
    db: Session, user_id: int, *, limit: int = 30, offset: int = 0
) -> tuple[list[Notification], int]:
    stmt = (
        select(Notification)
        .where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    count_stmt = select(func.count(Notification.id)).where(Notification.user_id == user_id)
    items = list(db.scalars(stmt).all())
    total = int(db.scalar(count_stmt) or 0)
    return items, total


def unread_notification_count(db: Session, user_id: int) -> int:
    stmt = select(func.count(Notification.id)).where(
        Notification.user_id == user_id,
        Notification.is_read.is_(False),
    )
    return int(db.scalar(stmt) or 0)


def mark_notification_read(db: Session, notification_id: int, user_id: int) -> bool:
    notif = db.scalar(
        select(Notification).where(Notification.id == notification_id, Notification.user_id == user_id)
    )
    if not notif:
        return False
    notif.is_read = True
    db.commit()
    return True


def mark_all_read(db: Session, user_id: int) -> int:
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()
    return int(result.rowcount or 0)
