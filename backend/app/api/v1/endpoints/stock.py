"""
出入库接口：入库仅管理员，出库后续在同一个路由文件里补
"""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models.user import User
from app.schemas.stock import (
    StockInRequest,
    StockInResponse,
    StockOutRequest,
    StockOutResponse,
)
from app.services import stock_service

router = APIRouter()


@router.post(
    "/in",
    response_model=StockInResponse,
    status_code=status.HTTP_201_CREATED,
    summary="化学品入库（仅管理员）",
)
def stock_in(
    body: StockInRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return stock_service.stock_in(db, body, current_user)


@router.post(
    "/out",
    response_model=StockOutResponse,
    status_code=status.HTTP_201_CREATED,
    summary="化学品出库（登录用户，学生可出库）",
)
def stock_out(
    body: StockOutRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return stock_service.stock_out(db, body, current_user)
