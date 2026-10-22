"""
用户相关的请求/响应模型
"""
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.models.user import UserRole, UserStatus


class UserUpdate(BaseModel):
    """管理员维护的基本资料；密码与状态通过单独接口修改。"""
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    username: str = Field(min_length=1, max_length=50)
    user_no: str | None = Field(default=None, max_length=30)
    real_name: str = Field(min_length=1, max_length=50)
    role: UserRole

    @field_validator("user_no")
    @classmethod
    def empty_number(cls, value):
        return value or None


class PasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: Annotated[str, StringConstraints(strip_whitespace=False)] = Field(min_length=6, max_length=72)

    @field_validator("password")
    @classmethod
    def check_password(cls, value):
        # bcrypt 最多处理 72 字节，不能只限制字符数。
        if not value.strip() or len(value.encode("utf-8")) > 72:
            raise ValueError("密码不能为空白，且 UTF-8 编码不能超过 72 字节")
        return value


class UserCreate(UserUpdate, PasswordReset):
    pass


class UserStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: UserStatus


class UserOut(BaseModel):
    """返回给前端的用户信息（不含密码哈希）"""
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_no: str | None
    username: str
    real_name: str
    role: UserRole
    status: int
    face_registered: bool
    created_at: datetime
    updated_at: datetime


class UserPage(BaseModel):
    items: list[UserOut]
    total: int
    page: int
    size: int
