"""
用户接口
"""
from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.crud import user as user_crud
from app.models.user import User, UserRole, UserStatus
from app.schemas.user import UserOut, UserCreate, UserUpdate, UserPage, UserStatusUpdate, PasswordReset
from app.services import user_service

router = APIRouter()


@router.get("/me", response_model=UserOut, summary="获取当前登录用户信息")
def read_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.get("", response_model=UserPage, summary="用户分页列表", dependencies=[Depends(require_admin)])
def list_users(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
               keyword: str | None = Query(None, max_length=50), role: UserRole | None = None,
               status: UserStatus | None = None, laboratory_id: int | None = Query(None, ge=1),
               db: Session = Depends(get_db)):
    items, total = user_crud.list_users(db, page=page, size=size,
                                      keyword=keyword.strip() if keyword else None, role=role, status=status,
                                      laboratory_id=laboratory_id)
    return UserPage(items=[UserOut.model_validate(u) for u in items], total=total, page=page, size=size)


@router.post("", response_model=UserOut, status_code=201, summary="新增用户",
             dependencies=[Depends(require_admin)])
def create_user(body: UserCreate, db: Session = Depends(get_db)):
    return user_service.create_user(db, body)


@router.delete("/{user_id}", status_code=204, summary="删除无业务记录的用户")
def delete_user(user_id: int = Path(ge=1), db: Session = Depends(get_db), actor: User = Depends(require_admin)):
    user_service.delete_user(db, user_id, actor)


@router.put("/{user_id}", response_model=UserOut, summary="修改用户资料")
def update_user(user_id: int, body: UserUpdate, db: Session = Depends(get_db),
                actor: User = Depends(require_admin)):
    return user_service.update_user(db, user_id, body, actor)


@router.put("/{user_id}/status", response_model=UserOut, summary="启用或禁用用户")
def update_status(user_id: int, body: UserStatusUpdate, db: Session = Depends(get_db),
                  actor: User = Depends(require_admin)):
    return user_service.update_user(db, user_id, body, actor, action="status")


@router.put("/{user_id}/password", response_model=UserOut, summary="重置用户密码")
def reset_password(user_id: int, body: PasswordReset, db: Session = Depends(get_db),
                   actor: User = Depends(require_admin)):
    return user_service.update_user(db, user_id, body, actor, action="password")
