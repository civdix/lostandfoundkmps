from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.claim import Claim, ClaimStatus
from app.models.item import Item, ItemStatus, ItemType
from app.models.match import Match, MatchStatus
from app.models.user import User, UserRole
from app.repositories.claim_repository import ClaimRepository
from app.repositories.item_repository import ItemRepository
from app.services.audit_service import log_action
from app.services.notification_service import notify_branch_admins, notify_user


class ClaimError(ValueError):
    """Raised when a claim or handover rule is violated."""


def submit_claim(
    db: Session,
    *,
    item_id: int,
    claimant: User,
    claim_reason: str,
    verification_answer: str,
    lost_when: str | None = None,
    verification_question: str | None = None,
    proof_image_path: str | None = None,
    ip_address: str | None = None,
) -> Claim:
    item = ItemRepository(db).get_by_id(item_id)
    if not item:
        raise ClaimError("Item not found.")
    if item.type != ItemType.FOUND.value:
        raise ClaimError("Claims can only be submitted for found items.")
    if item.status not in {
        ItemStatus.PUBLISHED.value,
        ItemStatus.CLAIMED.value,
        ItemStatus.UNDER_VERIFICATION.value,
    }:
        raise ClaimError("This item is no longer available for claims.")

    claim_repo = ClaimRepository(db)
    if claim_repo.has_active_claim_by_user(item.id, claimant.id):
        raise ClaimError("You already have an active claim on this item.")

    claim = Claim(
        item_id=item.id,
        claimant_id=claimant.id,
        claim_reason=claim_reason.strip(),
        verification_question=verification_question.strip() if verification_question else "Identifying feature / ownership proof",
        verification_answer=verification_answer.strip(),
        lost_when=lost_when.strip() if lost_when else None,
        proof_image_path=proof_image_path,
        status=ClaimStatus.PENDING.value,
    )
    claim_repo.create(claim)

    if item.status == ItemStatus.PUBLISHED.value:
        item.status = ItemStatus.CLAIMED.value

    log_action(
        db,
        user_id=claimant.id,
        action="CLAIM_SUBMITTED",
        entity_type="claim",
        entity_id=claim.id,
        metadata={"item_id": item.id, "item_code": item.item_code},
        ip_address=ip_address,
    )

    notify_user(
        db,
        user_id=claimant.id,
        title="Claim Submitted",
        message=f"Your claim for {item.item_code} has been submitted and is awaiting branch verification.",
        notification_type="CLAIM_SUBMITTED",
        related_item_id=item.id,
        related_claim_id=claim.id,
    )
    notify_branch_admins(
        db,
        branch_id=item.branch_id,
        title=f"New Claim #{claim.id} Submitted",
        message=f"{claimant.full_name} submitted a claim for {item.title} ({item.item_code}).",
        notification_type="CLAIM_SUBMITTED",
        related_item_id=item.id,
        related_claim_id=claim.id,
    )

    db.commit()
    db.refresh(claim)
    return claim


def review_claim(
    db: Session,
    *,
    claim_id: int,
    reviewer: User,
    action: str,
    review_notes: str | None = None,
    ip_address: str | None = None,
) -> Claim:
    claim_repo = ClaimRepository(db)
    claim = claim_repo.get_by_id(claim_id)
    if not claim:
        raise ClaimError("Claim not found.")

    item = claim.item
    if reviewer.role == UserRole.BRANCH_ADMIN.value and reviewer.branch_id != item.branch_id:
        raise ClaimError("Branch Admins can only review claims for their own branch.")
    if reviewer.role not in {
        UserRole.TEACHER.value,
        UserRole.BRANCH_ADMIN.value,
        UserRole.SUPER_ADMIN.value,
    }:
        raise ClaimError("Not authorized to review claims.")

    normalized_action = action.strip().upper()
    claim.reviewed_by = reviewer.id
    claim.reviewed_at = datetime.now(timezone.utc)
    if review_notes:
        claim.review_notes = review_notes.strip()

    if normalized_action == "APPROVE":
        claim.status = ClaimStatus.APPROVED.value
        item.status = ItemStatus.READY_FOR_COLLECTION.value

        # Reject other pending claims for the same item
        other_claims = list(
            db.scalars(
                select(Claim).where(
                    Claim.item_id == item.id,
                    Claim.id != claim.id,
                    Claim.status.in_([
                        ClaimStatus.PENDING.value,
                        ClaimStatus.UNDER_REVIEW.value,
                        ClaimStatus.MORE_INFO_REQUESTED.value,
                    ]),
                )
            ).all()
        )
        for other in other_claims:
            other.status = ClaimStatus.REJECTED.value
            other.reviewed_by = reviewer.id
            other.reviewed_at = datetime.now(timezone.utc)
            other.review_notes = "Another claim for this item was verified and approved."
            notify_user(
                db,
                user_id=other.claimant_id,
                title="Claim Closed",
                message=f"Your claim #{other.id} for {item.item_code} was closed because ownership was verified with another claimant.",
                notification_type="CLAIM_REJECTED",
                related_item_id=item.id,
                related_claim_id=other.id,
            )

        log_action(
            db,
            user_id=reviewer.id,
            action="CLAIM_APPROVED",
            entity_type="claim",
            entity_id=claim.id,
            metadata={"item_id": item.id, "item_code": item.item_code},
            ip_address=ip_address,
        )
        branch_name = item.branch.name if item.branch else "your school branch"
        notify_user(
            db,
            user_id=claim.claimant_id,
            title="Your item is ready for collection!",
            message=(
                f"Your claim #{claim.id} for {item.item_code} has been approved. "
                f"Please collect it from the Lost & Found desk at {branch_name}."
            ),
            notification_type="CLAIM_APPROVED",
            related_item_id=item.id,
            related_claim_id=claim.id,
        )

    elif normalized_action == "REJECT":
        claim.status = ClaimStatus.REJECTED.value
        remaining = db.scalars(
            select(Claim).where(
                Claim.item_id == item.id,
                Claim.id != claim.id,
                Claim.status.in_([
                    ClaimStatus.PENDING.value,
                    ClaimStatus.UNDER_REVIEW.value,
                    ClaimStatus.MORE_INFO_REQUESTED.value,
                ]),
            )
        ).first()
        if not remaining and item.status in {ItemStatus.CLAIMED.value, ItemStatus.UNDER_VERIFICATION.value}:
            item.status = ItemStatus.PUBLISHED.value

        log_action(
            db,
            user_id=reviewer.id,
            action="CLAIM_REJECTED",
            entity_type="claim",
            entity_id=claim.id,
            metadata={"item_id": item.id, "notes": review_notes},
            ip_address=ip_address,
        )
        notify_user(
            db,
            user_id=claim.claimant_id,
            title="Claim Rejected",
            message=f"Your claim #{claim.id} for {item.item_code} was rejected.{f' Note: {review_notes}' if review_notes else ''}",
            notification_type="CLAIM_REJECTED",
            related_item_id=item.id,
            related_claim_id=claim.id,
        )

    elif normalized_action == "REQUEST_INFO":
        claim.status = ClaimStatus.MORE_INFO_REQUESTED.value
        item.status = ItemStatus.UNDER_VERIFICATION.value
        log_action(
            db,
            user_id=reviewer.id,
            action="CLAIM_MORE_INFO_REQUESTED",
            entity_type="claim",
            entity_id=claim.id,
            metadata={"item_id": item.id, "notes": review_notes},
            ip_address=ip_address,
        )
        notify_user(
            db,
            user_id=claim.claimant_id,
            title="More Information Requested for Claim",
            message=f"Reviewer requested additional details for claim #{claim.id}: {review_notes or 'Please add more identifying details.'}",
            notification_type="CLAIM_MORE_INFO",
            related_item_id=item.id,
            related_claim_id=claim.id,
        )
    else:
        raise ClaimError("Invalid review action.")

    db.commit()
    db.refresh(claim)
    return claim


def submit_claim_followup(
    db: Session, *, claim_id: int, claimant: User, additional_answer: str, ip_address: str | None = None
) -> Claim:
    claim = ClaimRepository(db).get_by_id(claim_id)
    if not claim:
        raise ClaimError("Claim not found.")
    if claim.claimant_id != claimant.id:
        raise ClaimError("You can only update your own claim.")
    if claim.status != ClaimStatus.MORE_INFO_REQUESTED.value:
        raise ClaimError("Additional information is not currently requested for this claim.")

    claim.verification_answer = f"{claim.verification_answer}\n\n[Follow-up]: {additional_answer.strip()}"
    claim.status = ClaimStatus.UNDER_REVIEW.value
    log_action(
        db,
        user_id=claimant.id,
        action="CLAIM_INFO_UPDATED",
        entity_type="claim",
        entity_id=claim.id,
        metadata={"item_id": claim.item_id},
        ip_address=ip_address,
    )
    notify_branch_admins(
        db,
        branch_id=claim.item.branch_id,
        title=f"Follow-up Provided for Claim #{claim.id}",
        message=f"{claimant.full_name} replied to the verification request on {claim.item.item_code}.",
        notification_type="CLAIM_INFO_UPDATED",
        related_item_id=claim.item_id,
        related_claim_id=claim.id,
    )
    db.commit()
    db.refresh(claim)
    return claim


def record_handover(
    db: Session,
    *,
    item_id: int,
    admin: User,
    returned_to: str,
    handover_notes: str | None = None,
    ip_address: str | None = None,
) -> Item:
    item = ItemRepository(db).get_by_id(item_id)
    if not item:
        raise ClaimError("Item not found.")
    if admin.role == UserRole.BRANCH_ADMIN.value and admin.branch_id != item.branch_id:
        raise ClaimError("You can only record handovers for your own branch.")
    if admin.role not in {UserRole.TEACHER.value, UserRole.BRANCH_ADMIN.value, UserRole.SUPER_ADMIN.value}:
        raise ClaimError("Not authorized to record physical handover.")
    if item.status != ItemStatus.READY_FOR_COLLECTION.value:
        raise ClaimError("Item must be READY_FOR_COLLECTION before recording handover.")

    item.status = ItemStatus.RETURNED.value
    item.returned_to = returned_to.strip()
    item.returned_by = admin.id
    item.returned_at = datetime.now(timezone.utc)
    item.handover_notes = handover_notes.strip() if handover_notes else None

    # Confirm any associated matches and notify approved claimant
    approved_claim = db.scalar(
        select(Claim).where(Claim.item_id == item.id, Claim.status == ClaimStatus.APPROVED.value)
    )
    if approved_claim:
        notify_user(
            db,
            user_id=approved_claim.claimant_id,
            title="Item Handed Over & Returned",
            message=f"Item {item.item_code} has been marked as RETURNED to {item.returned_to}.",
            notification_type="ITEM_RETURNED",
            related_item_id=item.id,
            related_claim_id=approved_claim.id,
        )

    matches = list(db.scalars(select(Match).where(Match.found_item_id == item.id)).all())
    for m in matches:
        m.status = MatchStatus.CONFIRMED.value

    log_action(
        db,
        user_id=admin.id,
        action="ITEM_RETURNED",
        entity_type="item",
        entity_id=item.id,
        metadata={
            "item_code": item.item_code,
            "returned_to": item.returned_to,
            "handover_notes": item.handover_notes,
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(item)
    return item
