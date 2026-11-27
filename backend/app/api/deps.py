"""
路由公共依赖：从 Bearer token 解析出当前登录用户；管理员权限校验
"""
import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.crud import user as user_crud
from app.models.laboratory import LaboratoryAccount
from app.models.user import User, UserRole, UserStatus
from app.services.laboratory_service import LaboratoryAccess, resolve_access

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

    if 'terminal_session' in payload:
        raise _unauthorized("请使用个人账号重新登录")
    return payload


def personal_user(claims: dict, db: Session) -> User:
    if "laboratory_account" in claims:
        raise HTTPException(403, "请使用管理员或教师账号")
    user = user_crud.get_user_by_id(db, int(claims['sub']))
    if user is None:
        raise _unauthorized("用户不存在")
    if user.status != UserStatus.ENABLED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号已被禁用")
    if user.role == UserRole.STUDENT:
        raise _unauthorized("请使用实验室账号登录")
    return user


def get_current_user(claims: dict = Depends(get_current_claims), db: Session = Depends(get_db)) -> User:
    return personal_user(claims, db)


def terminal_account(db: Session, claims: dict) -> LaboratoryAccount:
    account = db.get(LaboratoryAccount, int(claims["sub"]))
    if account is not None and not account.enabled:
        raise _unauthorized("实验室账号已禁用，请联系管理员")
    if account is None or account.credential_version != claims["laboratory_account"]["version"]:
        raise _unauthorized("实验室账号已变更，请重新登录")
    return account


def authenticated_session(claims: dict = Depends(get_current_claims), db: Session = Depends(get_db)) -> int | str:
    if "laboratory_account" in claims:
        terminal_account(db, claims)
        return claims["laboratory_account"]["session"]
    return personal_user(claims, db).id


def scoped_access(db: Session, claims: dict, laboratory_id: int | None) -> LaboratoryAccess:
    if "laboratory_account" not in claims:
        return resolve_access(db, personal_user(claims, db), laboratory_id)
    account = terminal_account(db, claims)
    if laboratory_id is not None and laboratory_id != account.laboratory_id:
        raise HTTPException(403, "此终端仅可访问所属实验室")
    return LaboratoryAccess(
        None, account.laboratory_id, UserRole.STUDENT, claims["laboratory_account"]["session"],
        account.credential_version,
    )


def laboratory_read_access(
    laboratory_id: int | None = Header(None, alias="X-Laboratory-Id", ge=1),
    claims: dict = Depends(get_current_claims), db: Session = Depends(get_db),
) -> LaboratoryAccess:
    return scoped_access(db, claims, laboratory_id)


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """仅允许管理员访问"""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可执行此操作")
    return current_user


def laboratory_access(
    laboratory_id: int | None = Header(None, alias="X-Laboratory-Id", ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LaboratoryAccess:
    return resolve_access(db, current_user, laboratory_id)
