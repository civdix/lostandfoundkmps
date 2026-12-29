from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import render_template, require_web_user, verify_csrf_from_value
from app.core.database import get_db
from app.models.user import User
from app.services.notification_service import (
    list_user_notifications,
    mark_all_read,
    mark_notification_read,
)

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_class=HTMLResponse)
def notifications_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    notifications, total = list_user_notifications(db, current_user.id, limit=50, offset=0)
    return render_template(
        request,
        db,
        "notifications/list.html",
        current_user=current_user,
        notifications=notifications,
        total=total,
    )


@router.post("/{notification_id}/read")
def mark_read_route(
    notification_id: int,
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    verify_csrf_from_value(request, csrf_token)
    mark_notification_read(db, notification_id, current_user.id)
    return RedirectResponse(url="/notifications", status_code=303)


@router.post("/read-all")
def mark_all_read_route(
    request: Request,
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    verify_csrf_from_value(request, csrf_token)
    mark_all_read(db, current_user.id)
    return RedirectResponse(
        url="/notifications?success=" + quote("All notifications marked as read."),
        status_code=303,
    )
