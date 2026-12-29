from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field


class ItemCreate(BaseModel):
    type: str = Field(pattern="^(LOST|FOUND)$")
    title: str = Field(min_length=2, max_length=200)
    description: str = Field(min_length=3, max_length=2000)
    category: str = Field(min_length=2, max_length=100)
    subcategory: str | None = Field(default=None, max_length=100)
    brand: str | None = Field(default=None, max_length=100)
    color: str | None = Field(default=None, max_length=60)
    size: str | None = Field(default=None, max_length=60)
    branch_id: int
    found_location: str | None = Field(default=None, max_length=200)
    lost_location: str | None = Field(default=None, max_length=200)
    lost_date: date | None = None
    found_date: date | None = None
    approximate_time: str | None = Field(default=None, max_length=60)
    additional_details: str | None = Field(default=None, max_length=2000)


class ItemPublicRead(BaseModel):
    """Privacy-safe representation of an item for public search/detail."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    item_code: str
    type: str
    title: str
    description: str
    category: str
    brand: str | None = None
    color: str | None = None
    size: str | None = None
    image_path: str | None = None
    branch_id: int
    found_location: str | None = None
    lost_location: str | None = None
    lost_date: date | None = None
    found_date: date | None = None
    status: str
    visibility: str
    created_at: datetime
