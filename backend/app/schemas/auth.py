"""认证相关的请求/响应模型。"""
from datetime import datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AccountRole = Literal["system_admin", "project_manager", "annotator", "practice_student"]


class RegisterRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)
    display_name: str = Field(default="", max_length=64)


class UserAdminCreate(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)
    display_name: str = Field(default="", max_length=64)
    roles: list[AccountRole] = Field(default_factory=list)
    can_adjudicate: bool = False


class UserAdminUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=64)
    roles: list[AccountRole] | None = None
    can_adjudicate: bool | None = None
    is_active: bool | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    display_name: str
    is_admin: bool
    roles: list[str] = Field(default_factory=list)
    can_adjudicate: bool = False
    is_active: bool = True
    created_at: datetime
