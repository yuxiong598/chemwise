"""
试剂瓶查询接口：按瓶号查询，所有登录用户可用
"""
from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from app.api.deps import authenticated_session, laboratory_read_access
from app.core.database import get_db
from app.schemas.bottle import BottleOut
from app.services import bottle_qr, stock_service
from app.services.laboratory_service import LaboratoryAccess

router = APIRouter()


@router.post("/decode-qr", summary="识别学校瓶号二维码", dependencies=[Depends(authenticated_session)])
def decode_bottle_qr(photo: bytes = Body(media_type="image/jpeg")) -> dict[str, str]:
    return {"bottle_no": bottle_qr.decode_school_bottle_qr(photo)}


@router.get(
    "/{bottle_no}",
    response_model=BottleOut,
    summary="按瓶号查询试剂瓶",
)
def get_bottle(bottle_no: str, db: Session = Depends(get_db), access: LaboratoryAccess = Depends(laboratory_read_access)):
    return stock_service.get_bottle_or_404(db, bottle_no, laboratory_id=access.laboratory_id)
