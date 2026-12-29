from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class BranchCreate(BaseModel):
    name: str = Field(min_length=3, max_length=200)
    short_name: str = Field(min_length=2, max_length=80)
    location: str = Field(min_length=2, max_length=120)
    address: str | None = None
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=40)


class BranchUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=3, max_length=200)
    short_name: str | None = Field(default=None, min_length=2, max_length=80)
    location: str | None = Field(default=None, min_length=2, max_length=120)
    address: str | None = None
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=40)
    is_active: bool | None = None


class BranchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    short_name: str
    location: str
    address: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    is_active: bool
    created_at: datetime
