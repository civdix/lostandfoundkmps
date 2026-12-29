from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class ClaimCreate(BaseModel):
    claim_reason: str = Field(min_length=5, max_length=2000)
    verification_answer: str = Field(min_length=2, max_length=2000)
    lost_when: str | None = Field(default=None, max_length=120)
    verification_question: str | None = Field(default=None, max_length=500)


class ClaimReview(BaseModel):
    action: str = Field(pattern="^(APPROVE|REJECT|REQUEST_INFO)$")
    review_notes: str | None = Field(default=None, max_length=2000)


class ClaimRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    item_id: int
    claimant_id: int
    status: str
    lost_when: str | None = None
    review_notes: str | None = None
    created_at: datetime
    reviewed_at: datetime | None = None
