"""Auth and user-management schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import RoleName
from app.schemas.common import ORMModel


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class RoleOut(ORMModel):
    id: int
    name: str
    display_name: str
    description: str


class UserOut(ORMModel):
    id: int
    username: str
    email: str | None
    full_name: str
    role: RoleOut
    is_active: bool
    must_change_password: bool
    last_login_at: datetime | None
    locked_until: datetime | None
    created_at: datetime
    deactivated_at: datetime | None


class MeOut(UserOut):
    permissions: list[str]


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: MeOut


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class UserCreateIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr | None = None
    role: RoleName
    password: str = Field(min_length=1, max_length=128)
    must_change_password: bool = True


class UserUpdateIn(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    email: EmailStr | None = None
    role: RoleName | None = None
    reason: str | None = Field(default=None, max_length=2000)


class PasswordResetIn(BaseModel):
    new_password: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=3, max_length=2000)


class AssigneeOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
