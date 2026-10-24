"""管理员为已核对身份的用户录入/删除人脸，支持首次管理员引导。"""
from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy.orm import Session
from app.api.deps import require_admin
from app.core.database import get_db
from app.models.user import User
from app.schemas.face import FaceEnrollment
from app.services import face_service

router = APIRouter()


@router.post('/users/{user_id}', summary='管理员录入三张人脸样本')
def enroll(body: FaceEnrollment, request: Request, user_id: int = Path(ge=1),
           actor: User = Depends(require_admin), db: Session = Depends(get_db)):
    face_service.face_rate_limit.check(request.client.host if request.client else 'unknown')
    return face_service.enroll(db, user_id, body.images, actor)


@router.delete('/users/{user_id}', summary='管理员删除人脸并使旧验证状态失效')
def remove(user_id: int = Path(ge=1), actor: User = Depends(require_admin), db: Session = Depends(get_db)):
    return face_service.remove(db, user_id, actor)
