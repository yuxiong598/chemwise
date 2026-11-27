from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.stock_operation_verification import StockOperationVerification
from app.models.laboratory import LaboratoryAccount, LaboratoryMember
from app.models.user import User, UserRole, UserStatus
from app.schemas.face import StockOperation
from app.schemas.stock import StockInRequest
from app.services import face_service
from app.services.laboratory_service import LaboratoryAccess, get_laboratory

VERIFICATION_LIFETIME = timedelta(minutes=10)
RETRY_LIFETIME = timedelta(days=1)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def proof_id(access: LaboratoryAccess, token: str) -> str:
    return _digest(f"{access.terminal_session}:{token}" if access.terminal_session else token)


def issue(db: Session, access: LaboratoryAccess, operation: StockOperation, image: str, *,
          match: tuple[User, str] | None = None) -> str:
    if match is None:
        user = access.user
        version = face_service.confirm_identity(db, user, image)
    else:
        user, version = match
    now = _utcnow()
    db.execute(delete(StockOperationVerification).where(
        StockOperationVerification.expires_at < now - RETRY_LIFETIME
    ))
    token = token_urlsafe(32)
    db.add(StockOperationVerification(
        id=proof_id(access, token), user_id=user.id, laboratory_id=access.laboratory_id,
        operation=operation, face_version=version, expires_at=now + VERIFICATION_LIFETIME,
    ))
    db.commit()
    return token


def _require_verification(message: str) -> HTTPException:
    return HTTPException(403, message, headers={"X-Stock-Face-Verification": "required"})


def terminal_student(db: Session, access: LaboratoryAccess, operation: StockOperation | None,
                     token: str | None, *, writing: bool = False) -> LaboratoryAccess:
    if writing:
        get_laboratory(db, access.laboratory_id, for_update=True)
        account = db.get(LaboratoryAccount, access.laboratory_id, with_for_update=True, populate_existing=True)
        if account is None or not account.enabled or account.credential_version != access.terminal_version:
            raise HTTPException(401, "实验室账号已变更，请重新登录", headers={"WWW-Authenticate": "Bearer"})
    proof = db.get(StockOperationVerification, proof_id(access, token)) if token else None
    if (proof is None or proof.laboratory_id != access.laboratory_id or proof.operation not in ("borrow", "return")
            or (operation is not None and proof.operation != operation)):
        raise _require_verification("请先刷脸确认本次操作")
    user = db.get(User, proof.user_id, with_for_update=writing)
    membership = db.get(LaboratoryMember, (access.laboratory_id, proof.user_id), with_for_update=writing)
    if (user is None or user.role != UserRole.STUDENT or user.status != UserStatus.ENABLED
            or membership is None or membership.role != UserRole.STUDENT.value):
        raise _require_verification("当前学生档案已失效，请重新刷脸")
    if not writing and (proof.request_hash or proof.expires_at <= _utcnow()
                        or not face_service.is_verified(db, user, {"face_version": proof.face_version})):
        raise _require_verification("本次验证已失效，请重新刷脸")
    return LaboratoryAccess(user, access.laboratory_id, UserRole.STUDENT, access.terminal_session, access.terminal_version)


def execute(
    db: Session, access: LaboratoryAccess, operation: StockOperation, token: str | None,
    body: BaseModel, apply: Callable[[], BaseModel],
) -> BaseModel | dict:
    request_key = None
    if isinstance(body, StockInRequest) and body.request_id:
        request_key = _digest(f"{access.user.id}:{access.laboratory_id}:{body.request_id}")
        if access.laboratory_id is None:
            # 未启用实验室的实例没有实验室行锁，按办理人串行处理此请求。
            db.execute(select(User.id).where(User.id == access.user.id).with_for_update()).scalar_one()
    proof = db.get(
        StockOperationVerification, proof_id(access, token), with_for_update=True, populate_existing=True,
    ) if token else None
    if (proof is None or proof.user_id != access.user.id or proof.laboratory_id != access.laboratory_id
            or proof.operation != operation):
        raise _require_verification("请先刷脸确认本次操作")
    now = _utcnow()
    request_hash = _digest(body.model_dump_json())
    if proof.request_hash:
        # 同一请求在响应丢失后可读取原结果，凭据不能提交另一笔操作。
        if proof.request_hash == request_hash and proof.expires_at + RETRY_LIFETIME > now:
            return proof.result
        raise _require_verification("本次验证已使用，请重新刷脸")
    if proof.expires_at <= now or not face_service.is_verified(
        db, access.user, {"face_version": proof.face_version}, lock=bool(access.terminal_session),
    ):
        raise _require_verification("本次验证已失效，请重新刷脸")

    try:
        if request_key:
            previous = db.scalar(select(StockOperationVerification).where(
                StockOperationVerification.request_key == request_key
            ).with_for_update())
            if previous is not None:
                if previous.request_hash != request_hash or previous.expires_at + RETRY_LIFETIME <= now:
                    raise HTTPException(409, "该入库请求已提交，请核对入库记录后重新开始")
                proof.request_hash = request_hash
                proof.result = previous.result
                db.commit()
                return proof.result
        result = apply()
        proof.request_key = request_key
        proof.request_hash = request_hash
        proof.result = result.model_dump(mode="json")
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise
