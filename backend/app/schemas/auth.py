from datetime import datetime
from typing import Literal

from pydantic import EmailStr, Field

from app.schemas.common import CamelModel

RoleLiteral = Literal["reception", "orthopaedics", "admin"]
DepartmentLiteral = Literal["orthopaedics"]


class AuthUserSchema(CamelModel):
    id: str
    email: str
    display_name: str
    role: RoleLiteral
    department: DepartmentLiteral | None = None
    must_change_password: bool = False


class LoginRequest(CamelModel):
    email: str = Field(..., min_length=1, max_length=160)
    password: str = Field(..., min_length=1, max_length=200)


class LoginResponse(CamelModel):
    access_token: str
    token_type: str = "bearer"
    refresh_token: str | None = None
    user: AuthUserSchema


class RefreshRequest(CamelModel):
    refresh_token: str | None = None


class ChangePasswordRequest(CamelModel):
    old_password: str = Field(..., min_length=1, max_length=200)
    new_password: str = Field(..., min_length=8, max_length=200)


class AdminUserCreate(CamelModel):
    email: EmailStr
    display_name: str = Field(..., min_length=2, max_length=120)
    role: RoleLiteral
    department: DepartmentLiteral | None = None
    password: str = Field(..., min_length=8, max_length=200)
    must_change_password: bool = True


class AdminUserUpdate(CamelModel):
    display_name: str | None = Field(None, min_length=2, max_length=120)
    role: RoleLiteral | None = None
    department: DepartmentLiteral | None = None
    is_active: bool | None = None
    must_change_password: bool | None = None


class AdminResetPasswordRequest(CamelModel):
    temporary_password: str = Field(..., min_length=8, max_length=200)


class AdminUserResponse(CamelModel):
    id: str
    email: str
    display_name: str
    role: RoleLiteral
    department: DepartmentLiteral | None = None
    is_active: bool
    must_change_password: bool
    created_at: datetime
    updated_at: datetime
