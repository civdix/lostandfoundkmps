from datetime import date

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=150)
    password: str = Field(min_length=8, max_length=128)
    date_of_birth: date
    role: str = Field(default="STUDENT")
    admission_no: str | None = Field(default=None, max_length=60)
    employee_id: str | None = Field(default=None, max_length=60)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=30)
    branch_id: int | None = None
    class_name: str | None = Field(default=None, max_length=30)
    section: str | None = Field(default=None, max_length=20)
    student_id: str | None = Field(default=None, max_length=60)
