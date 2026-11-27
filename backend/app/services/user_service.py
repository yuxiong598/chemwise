"""用户管理：唯一性校验、账号保护与事务。"""
from fastapi import HTTPException
from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.crud import user as user_crud
from app.models.chemical_loan import ChemicalLoan
from app.models.laboratory import LaboratoryMember, TerminalSession
from app.models.ocr_record import OcrRecord
from app.models.stock_operation_verification import StockOperationVerification
from app.models.stock_record import StockRecord
from app.models.user import User, UserRole, UserStatus
from app.models.user_face import UserFace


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
                    password_hash="" if body.role == UserRole.STUDENT else hash_password(body.password))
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
        if current_actor is None or current_actor.role != UserRole.ADMIN or current_actor.status != UserStatus.ENABLED:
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
            if body.role == UserRole.STUDENT or user.role == UserRole.STUDENT:
                user.password_hash = ""
            for field, value in body.model_dump().items():
                setattr(user, field, value)
        elif action == "status":
            user.status = body.status
        else:
            if user.role == UserRole.STUDENT:
                raise HTTPException(400, "学生档案无需设置登录密码")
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


def delete_user(db: Session, user_id: int, actor: User) -> None:
    actor_id = actor.id
    try:
        admins = user_crud.lock_admins(db)
        current_actor = db.get(User, actor_id, populate_existing=True, with_for_update=True)
        if current_actor is None or current_actor.role != UserRole.ADMIN or current_actor.status != UserStatus.ENABLED:
            raise HTTPException(403, "仅启用的管理员可删除用户")
        if user_id == actor_id:
            raise HTTPException(400, "不能删除自己")
        user = db.get(User, user_id, populate_existing=True, with_for_update=True)
        if user is None:
            raise HTTPException(404, "用户不存在")
        if (user.role == UserRole.ADMIN and user.status == UserStatus.ENABLED
                and not any(admin.id != user_id and admin.status == UserStatus.ENABLED for admin in admins)):
            raise HTTPException(400, "必须保留至少一个启用的管理员")

        business_records = (
            select(StockRecord.id).where(StockRecord.operator_id == user_id),
            select(ChemicalLoan.id).where(or_(ChemicalLoan.borrower_id == user_id, ChemicalLoan.returned_by_id == user_id)),
            select(OcrRecord.id).where(OcrRecord.operator_id == user_id),
        )
        if any(db.scalar(query.limit(1).with_for_update()) is not None for query in business_records):
            raise HTTPException(409, "该账号已有业务记录，请禁用账号以保留历史记录")

        for model in (UserFace, LaboratoryMember, StockOperationVerification, TerminalSession):
            db.execute(delete(model).where(model.user_id == user_id))
        db.delete(user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "该账号仍有关联记录，请禁用账号以保留历史记录") from exc
    except Exception:
        db.rollback()
        raise
