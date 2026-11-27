"""
认证接口
"""
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import create_access_token, verify_password
from app.models.laboratory import LaboratoryAccount
from app.schemas.auth import (
    LaboratoryLoginResponse, LoginRequest, LoginResponse, SessionLaboratory, SessionResponse, TerminalSessionResponse,
)
from app.schemas.face import FaceRequest, StockFaceRequest, StockFaceResponse
from app.api.deps import get_current_claims, get_current_user, laboratory_read_access, personal_user, terminal_account
from app.models.user import User, UserRole
from app.services import auth_service, face_service, stock_operation
from app.services.laboratory_service import LaboratoryAccess, context_for, get_laboratory

router = APIRouter()


@router.post("/login", response_model=LoginResponse, summary="用户名密码登录")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = auth_service.authenticate(db, body.username, body.password)
    result = auth_service.login_response(user)
    result.context = context_for(db, user)
    return result


def terminal_laboratory(db, account):
    laboratory = get_laboratory(db, account.laboratory_id)
    return SessionLaboratory(id=laboratory.id, name=laboratory.name, role="student")


@router.post("/laboratory-login", response_model=LaboratoryLoginResponse, summary="实验室账号登录")
def laboratory_login(body: LoginRequest, db: Session = Depends(get_db)):
    account = db.scalar(select(LaboratoryAccount).where(LaboratoryAccount.username == body.username.strip()))
    if (account is None or len(body.password.encode("utf-8")) > 72
            or not verify_password(body.password, account.password_hash)):
        raise HTTPException(401, "实验室账号或密码错误")
    if not account.enabled:
        raise HTTPException(403, "实验室账号已禁用")
    return LaboratoryLoginResponse(
        laboratory=terminal_laboratory(db, account),
        access_token=create_access_token(account.laboratory_id, laboratory_session={
            "version": account.credential_version, "session": uuid4().hex,
        }),
    )


@router.post("/face-login", response_model=LoginResponse, summary="刷脸登录个人账号")
def face_login(body: FaceRequest, request: Request, db: Session = Depends(get_db)):
    face_service.face_rate_limit.check(request.client.host if request.client else "unknown")
    user, _ = face_service.identify_user(db, body.image_base64)
    result = auth_service.login_response(user, method="face")
    result.context = context_for(db, user)
    return result


@router.post("/stock-face", response_model=StockFaceResponse, summary="刷脸授权当前库存操作")
def stock_face(
    body: StockFaceRequest, request: Request, access: LaboratoryAccess = Depends(laboratory_read_access),
    db: Session = Depends(get_db),
):
    if access.terminal_session and body.operation not in ("borrow", "return"):
        raise HTTPException(403, "实验室终端仅可领用或归还")
    if body.operation == "inbound" and access.role == UserRole.STUDENT:
        raise HTTPException(403, "本实验室的入库操作仅限管理员和老师")
    face_service.face_rate_limit.check(request.client.host if request.client else "unknown")
    if access.terminal_session:
        user, version = face_service.identify_user(db, body.image_base64, laboratory_id=access.laboratory_id)
        proof = stock_operation.issue(db, access, body.operation, body.image_base64, match=(user, version))
        return StockFaceResponse(verification=proof, operator_name=user.real_name)
    return StockFaceResponse(verification=stock_operation.issue(db, access, body.operation, body.image_base64))


@router.get('/session', response_model=SessionResponse | TerminalSessionResponse, summary='获取当前会话')
def session(claims: dict = Depends(get_current_claims), db: Session = Depends(get_db)):
    if "laboratory_account" in claims:
        return TerminalSessionResponse(laboratory=terminal_laboratory(db, terminal_account(db, claims)))
    user = personal_user(claims, db)
    result = face_service.session_status(db, user, claims)
    result.context = context_for(db, user)
    return result


@router.post('/face-verify', response_model=LoginResponse, summary='为当前登录账号验证人脸')
def face_verify(body: FaceRequest, request: Request, user: User = Depends(get_current_user),
                claims: dict = Depends(get_current_claims), db: Session = Depends(get_db)):
    face_service.face_rate_limit.check(request.client.host if request.client else 'unknown')
    result = face_service.verify_identity(db, user, body.image_base64, claims)
    result.context = context_for(db, user)
    return result
