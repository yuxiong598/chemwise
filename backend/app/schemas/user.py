"""
用户相关的请求/响应模型
"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.user import UserRole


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
