from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr | None = None
    admission_no: str | None = Field(default=None, max_length=60)
    employee_id: str | None = Field(default=None, max_length=60)
    date_of_birth: date | None = None
    phone: str | None = Field(default=None, max_length=30)
    password: str = Field(min_length=8, max_length=128)
    role: str = "STUDENT"
    branch_id: int | None = None
    class_name: str | None = Field(default=None, max_length=30)
    section: str | None = Field(default=None, max_length=20)
    student_id: str | None = Field(default=None, max_length=60)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=30)
    role: str | None = None
    branch_id: int | None = None
    class_name: str | None = Field(default=None, max_length=30)
    section: str | None = Field(default=None, max_length=20)
    date_of_birth: date | None = None
    is_active: bool | None = None


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: EmailStr | None = None
    admission_no: str | None = None
    employee_id: str | None = None
    date_of_birth: date | None = None
    role: str
    branch_id: int | None = None
    class_name: str | None = None
    section: str | None = None
    is_active: bool
    created_at: datetime
