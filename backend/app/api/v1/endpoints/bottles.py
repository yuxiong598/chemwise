"""
试剂瓶查询接口：按瓶号查询，所有登录用户可用
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.schemas.bottle import BottleOut
from app.services import stock_service

router = APIRouter()


@router.get(
    "/{bottle_no}",
    response_model=BottleOut,
    summary="按瓶号查询试剂瓶",
    dependencies=[Depends(get_current_user)],
)
def get_bottle(bottle_no: str, db: Session = Depends(get_db)):
    return stock_service.get_bottle_or_404(db, bottle_no)
