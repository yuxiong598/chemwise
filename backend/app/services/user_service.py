"""用户管理：唯一性校验、账号保护与事务。"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.crud import user as user_crud
from app.models.user import User, UserRole, UserStatus


def _check_unique(db, body, user_id=None):
    for field, label in (("username", "用户名"), ("user_no", "学号/工号")):
        value = getattr(body, field)
        if value is None:
            continue
        statement = select(User.id).where(getattr(User, field) == value)
        if user_id is not None:
            statement = statement.where(User.id != user_id)
        if db.scalar(statement) is not None:
            raise HTTPException(400, f"{label}已存在")


def create_user(db: Session, body):
    try:
        _check_unique(db, body)
        user = User(**body.model_dump(exclude={"password"}),
                    password_hash=hash_password(body.password))
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        raise HTTPException(400, "用户名或学号/工号已存在")
    except Exception:
        db.rollback()
        raise


def update_user(db: Session, user_id: int, body, actor: User, *, action="profile"):
    actor_id = actor.id
    try:
        admins = user_crud.lock_admins(db)
        # 等待行锁后重新校验操作者，防止并发降级后继续执行管理操作。
        current_actor = db.scalar(select(User).where(User.id == actor_id).with_for_update()
                                  .execution_options(populate_existing=True))
        if current_actor.role != UserRole.ADMIN or current_actor.status != UserStatus.ENABLED:
            raise HTTPException(403, "仅启用的管理员可执行此操作")
        user = db.scalar(select(User).where(User.id == user_id).with_for_update()
                         .execution_options(populate_existing=True))
        if user is None:
            raise HTTPException(404, "用户不存在")
        removing_admin = ((action == "profile" and body.role != UserRole.ADMIN)
                          or (action == "status" and body.status == UserStatus.DISABLED))
        if removing_admin:
            if user.id == actor_id:
                raise HTTPException(400, "不能禁用自己或降低自己的管理员权限")
            enabled_admins = [a for a in admins if a.status == UserStatus.ENABLED]
            if user.role == UserRole.ADMIN and user.status == UserStatus.ENABLED and len(enabled_admins) <= 1:
                raise HTTPException(400, "必须保留至少一个启用的管理员")
        if action == "profile":
            _check_unique(db, body, user.id)
            for field, value in body.model_dump().items():
                setattr(user, field, value)
        elif action == "status":
            user.status = body.status
        else:
            user.password_hash = hash_password(body.password)
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        raise HTTPException(400, "用户名或学号/工号已存在")
    except Exception:
        db.rollback()
        raise
