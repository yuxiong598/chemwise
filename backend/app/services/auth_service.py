"""
认证业务逻辑：校验用户名密码、检查账号状态、签发 token
"""
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import create_access_token, verify_password
from app.crud import user as user_crud
from app.models.user import UserRole, UserStatus
from app.schemas.auth import LoginResponse
from app.schemas.user import UserOut


def authenticate(db: Session, username: str, password: str):
    user = user_crud.get_user_by_username(db, username)

    # 用户不存在和密码错误返回同一提示，避免被探测出哪些用户名存在
    if (user is None or user.role == UserRole.STUDENT or not user.password_hash
            or len(password.encode("utf-8")) > 72 or not verify_password(password, user.password_hash)):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")

    if user.status != UserStatus.ENABLED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号已被禁用")

    return user


def login_response(user, *, method: str = "password") -> LoginResponse:
    return LoginResponse(
        access_token=create_access_token(user.id, login_method=method),
        user=UserOut.model_validate(user), login_method=method,
    )
