"""
认证相关的请求/响应模型
"""
from pydantic import BaseModel, Field

from app.schemas.user import UserOut


class LoginRequest(BaseModel):
    """登录请求体"""
    username: str = Field(..., min_length=1, max_length=50, examples=["admin"])
    password: str = Field(..., min_length=1, max_length=72, examples=["admin123"])


class SessionLaboratory(BaseModel):
    id: int
    name: str
    role: str


class TerminalSessionResponse(BaseModel):
    laboratory: SessionLaboratory


class LaboratoryLoginResponse(TerminalSessionResponse):
    access_token: str
    token_type: str = "bearer"


class LaboratoryContext(BaseModel):
    laboratories: list[SessionLaboratory] = Field(default_factory=list)


class LoginResponse(BaseModel):
    """登录响应"""
    access_token: str
    token_type: str = "bearer"
    user: UserOut
    face_verified: bool = False
    login_method: str = 'password'
    context: LaboratoryContext = Field(default_factory=LaboratoryContext)


class SessionResponse(BaseModel):
    user: UserOut
    face_verified: bool
    login_method: str
    context: LaboratoryContext = Field(default_factory=LaboratoryContext)
