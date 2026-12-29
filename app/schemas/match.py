from datetime import datetime
from pydantic import BaseModel, ConfigDict


class MatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    lost_item_id: int
    found_item_id: int
    score: int
    matching_reasons: list[str]
    status: str
    created_at: datetime
