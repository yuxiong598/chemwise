"""
路由公共依赖：从 Bearer token 解析出当前登录用户；管理员权限校验
"""
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.crud import user as user_crud
from app.models.user import User, UserRole, UserStatus

# auto_error=False：缺少 token 时由我们自己统一返回 401，而不是 FastAPI 默认的错误
bearer_scheme = HTTPBearer(auto_error=False, description="登录接口返回的 access_token")


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_claims(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> dict:
    if credentials is None:
        raise _unauthorized("未登录或缺少 token")

    try:
        payload = decode_access_token(credentials.credentials)
        int(payload['sub'])
    except jwt.ExpiredSignatureError:
        raise _unauthorized("token 已过期，请重新登录")
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise _unauthorized("token 无效")

    return payload


def get_current_user(claims: dict = Depends(get_current_claims), db: Session = Depends(get_db)) -> User:
    user = user_crud.get_user_by_id(db, int(claims['sub']))
    if user is None:
        raise _unauthorized("用户不存在")
    if user.status != UserStatus.ENABLED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号已被禁用")
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """仅允许管理员访问"""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可执行此操作")
    return current_user


def require_face_verified(current_user: User = Depends(get_current_user),
                          claims: dict = Depends(get_current_claims),
                          db: Session = Depends(get_db)) -> User:
    from app.services.face_service import is_verified
    if not is_verified(db, current_user, claims):
        raise HTTPException(403, '请先到首页完成人脸身份验证，再办理出入库',
                            headers={'X-Face-Verification': 'required'})
    return current_user


def require_verified_admin(current_user: User = Depends(require_face_verified)) -> User:
    return require_admin(current_user)
