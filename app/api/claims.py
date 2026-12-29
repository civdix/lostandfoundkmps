from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.api.deps import (
    get_client_ip,
    render_template,
    require_web_user,
    verify_csrf_from_value,
)
from app.core.database import get_db
from app.core.storage import StorageValidationError, storage_backend
from app.models.user import User, UserRole
from app.repositories.claim_repository import ClaimRepository
from app.repositories.item_repository import ItemRepository
from app.services.claim_service import (
    ClaimError,
    submit_claim,
    submit_claim_followup,
)
from app.services.item_service import get_public_item_presentation

router = APIRouter(tags=["Claims"])


@router.get("/items/{item_id}/claim", response_class=HTMLResponse)
def create_claim_page(
    item_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    item = ItemRepository(db).get_by_id(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")
    view_item = get_public_item_presentation(item, current_user)
    return render_template(
        request,
        db,
        "claims/create.html",
        current_user=current_user,
        item=view_item,
    )


@router.post("/items/{item_id}/claim")
def submit_claim_route(
    item_id: int,
    request: Request,
    claim_reason: str = Form(...),
    verification_answer: str = Form(...),
    lost_when: str = Form(""),
    proof_image: UploadFile | None = File(default=None),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    verify_csrf_from_value(request, csrf_token)
    item = ItemRepository(db).get_by_id(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found.")

    proof_path: str | None = None
    if proof_image and proof_image.filename:
        try:
            proof_path = storage_backend.save_image(proof_image, subfolder="claims")
        except StorageValidationError as exc:
            view_item = get_public_item_presentation(item, current_user)
            return render_template(
                request,
                db,
                "claims/create.html",
                current_user=current_user,
                status_code=400,
                item=view_item,
                error=str(exc),
            )

    try:
        claim = submit_claim(
            db,
            item_id=item_id,
            claimant=current_user,
            claim_reason=claim_reason,
            verification_answer=verification_answer,
            lost_when=lost_when or None,
            proof_image_path=proof_path,
            ip_address=get_client_ip(request),
        )
    except ClaimError as exc:
        if proof_path:
            storage_backend.delete_file(proof_path)
        view_item = get_public_item_presentation(item, current_user)
        return render_template(
            request,
            db,
            "claims/create.html",
            current_user=current_user,
            status_code=400,
            item=view_item,
            error=str(exc),
        )

    return RedirectResponse(
        url=f"/claims/{claim.id}?success=" + quote("Your claim has been submitted for branch verification."),
        status_code=303,
    )


@router.get("/claims", response_class=HTMLResponse)
def list_claims_page(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    repo = ClaimRepository(db)
    if current_user.role == UserRole.SUPER_ADMIN.value:
        claims, total = repo.list_claims(limit=50, offset=0)
    elif current_user.role == UserRole.BRANCH_ADMIN.value:
        claims, total = repo.list_claims(branch_id=current_user.branch_id, limit=50, offset=0)
    else:
        claims, total = repo.list_claims(claimant_id=current_user.id, limit=50, offset=0)

    return render_template(
        request,
        db,
        "claims/list.html",
        current_user=current_user,
        claims=claims,
        total=total,
    )


@router.get("/claims/{claim_id}", response_class=HTMLResponse)
def claim_detail_page(
    claim_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    claim = ClaimRepository(db).get_by_id(claim_id)
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found.")

    is_owner = claim.claimant_id == current_user.id
    is_reviewer = (
        current_user.role in {UserRole.SUPER_ADMIN.value, UserRole.TEACHER.value}
        or (current_user.role == UserRole.BRANCH_ADMIN.value and current_user.branch_id == claim.item.branch_id)
    )
    if not (is_owner or is_reviewer):
        raise HTTPException(status_code=403, detail="You do not have permission to view this claim.")

    return render_template(
        request,
        db,
        "claims/detail.html",
        current_user=current_user,
        claim=claim,
        is_owner=is_owner,
        is_reviewer=is_reviewer,
    )


@router.post("/claims/{claim_id}/followup")
def claim_followup_submit(
    claim_id: int,
    request: Request,
    additional_answer: str = Form(...),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_web_user),
):
    verify_csrf_from_value(request, csrf_token)
    try:
        submit_claim_followup(
            db,
            claim_id=claim_id,
            claimant=current_user,
            additional_answer=additional_answer,
            ip_address=get_client_ip(request),
        )
    except ClaimError as exc:
        return RedirectResponse(url=f"/claims/{claim_id}?error=" + quote(str(exc)), status_code=303)

    return RedirectResponse(
        url=f"/claims/{claim_id}?success=" + quote("Additional verification details sent to reviewer."),
        status_code=303,
    )
