"""
出入库接口：入库仅管理员，出库后续在同一个路由文件里补
"""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models.user import User
from app.schemas.stock import StockInRequest, StockInResponse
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
