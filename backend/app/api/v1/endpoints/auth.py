"""
认证接口
"""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.auth import LoginRequest, LoginResponse, SessionResponse
from app.schemas.face import FaceRequest
from app.api.deps import get_current_claims, get_current_user
from app.models.user import User
from app.services import auth_service, face_service

router = APIRouter()


@router.post("/login", response_model=LoginResponse, summary="用户名密码登录")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    return auth_service.login(db, body.username, body.password)


@router.get('/session', response_model=SessionResponse, summary='获取当前会话及后端人脸验证状态')
def session(user: User = Depends(get_current_user), claims: dict = Depends(get_current_claims),
            db: Session = Depends(get_db)):
    return face_service.session_status(db, user, claims)


@router.post('/face-login', response_model=LoginResponse, summary='摄像头刷脸登录')
def face_login(body: FaceRequest, request: Request, db: Session = Depends(get_db)):
    face_service.face_rate_limit.check(request.client.host if request.client else 'unknown')
    return face_service.login_by_face(db, body.image_base64)


@router.post('/face-verify', response_model=LoginResponse, summary='为当前登录账号验证人脸')
def face_verify(body: FaceRequest, request: Request, user: User = Depends(get_current_user),
                claims: dict = Depends(get_current_claims), db: Session = Depends(get_db)):
    face_service.face_rate_limit.check(request.client.host if request.client else 'unknown')
    return face_service.verify_identity(db, user, body.image_base64, claims)
