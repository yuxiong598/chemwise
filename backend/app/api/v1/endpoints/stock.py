"""
出入库须本次登录通过人脸验证，入库仍仅管理员；记录查询与导出登录即可
"""
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_face_verified, require_verified_admin
from app.core.database import get_db
from app.models.stock_record import StockRecordType
from app.models.user import User, UserRole
from app.schemas.stock import (
    StockInRequest,
    StockInResponse,
    StockOutRequest,
    StockOutResponse,
    StockRecordPage,
    StockRecordSelection,
)
from app.services import stock_service
from app.services import loan_service
from app.schemas.loan import BorrowRequest, ReturnRequest, LoanOut, LoanPage

router = APIRouter()


@router.post('/borrow', response_model=LoanOut, status_code=201, summary='化学品领用（所有已验脸用户）')
def borrow_chemical(body: BorrowRequest, db: Session = Depends(get_db), current_user: User = Depends(require_face_verified)):
    return loan_service.borrow(db, body, current_user)


@router.post('/return', response_model=LoanOut, summary='化学品归还（学生归还本人领用单，教师和管理员可代还）')
def return_chemical(body: ReturnRequest, db: Session = Depends(get_db), current_user: User = Depends(require_face_verified)):
    return loan_service.return_loan(db, body, current_user)


@router.get('/loans', response_model=LoanPage, summary='领用状态列表（学生仅查询本人领用单）')
def list_loans(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
               chemical_id: int | None = Query(None, ge=1), active_only: bool = True,
               db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    borrower_id = current_user.id if current_user.role == UserRole.STUDENT else None
    return loan_service.list_loans(
        db, page=page, size=size, chemical_id=chemical_id, active_only=active_only, borrower_id=borrower_id,
    )


@router.post(
    "/in",
    response_model=StockInResponse,
    status_code=status.HTTP_201_CREATED,
    summary="化学品入库（已验脸的管理员）",
)
def stock_in(
    body: StockInRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_verified_admin),
):
    return stock_service.stock_in(db, body, current_user)


@router.post(
    "/out",
    response_model=StockOutResponse,
    status_code=status.HTTP_201_CREATED,
    summary="化学品出库（已验脸的登录用户，学生可出库）",
)
def stock_out(
    body: StockOutRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_face_verified),
):
    return stock_service.stock_out(db, body, current_user)


@router.get(
    "/records/export",
    summary="导出出入库记录 Excel",
    dependencies=[Depends(get_current_user)],
)
def export_records(
    record_type: StockRecordType | None = Query(
        None, alias="type", description="类型：in 入库 / out 出库"
    ),
    chemical_id: int | None = Query(None, ge=1, description="化学品 ID"),
    operator_id: int | None = Query(None, ge=1, description="操作人 ID"),
    operator_keyword: str | None = Query(None, max_length=50, description="操作人姓名 / 账号 / 学号工号，模糊匹配"),
    start_date: date | None = Query(None, description="开始日期，如 2026-10-01"),
    end_date: date | None = Query(None, description="结束日期，如 2026-10-31"),
    keyword: str | None = Query(None, max_length=100, description="瓶码 / 名称 / CAS 关键字"),
    db: Session = Depends(get_db),
):
    content, filename = stock_service.export_records(
        db,
        record_type=record_type,
        chemical_id=chemical_id,
        operator_id=operator_id,
        operator_keyword=operator_keyword,
        start_date=start_date,
        end_date=end_date,
        keyword=keyword,
    )
    return _excel_response(content, filename)


@router.post(
    "/records/export",
    summary="仅导出勾选的出入库日志（最多 1000 条）",
    dependencies=[Depends(get_current_user)],
)
def export_selected_records(body: StockRecordSelection, db: Session = Depends(get_db)):
    # 使用请求体传 ID，跨页选择也不受 URL 长度限制。
    content, filename = stock_service.export_records(db, record_ids=body.record_ids)
    return _excel_response(content, filename)


def _excel_response(content: bytes, filename: str):
    headers = {
        "Content-Disposition": (
            "attachment; filename=\"stock_records.xlsx\"; "
            f"filename*=UTF-8''{quote(filename)}"
        ),
        "Cache-Control": "no-store",
    }
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers=headers,
    )


@router.get(
    "/records",
    response_model=StockRecordPage,
    summary="出入库记录分页查询",
    dependencies=[Depends(get_current_user)],
)
def list_records(
    page: int = Query(1, ge=1, description="页码，从 1 开始"),
    size: int = Query(10, ge=1, le=100, description="每页条数"),
    record_type: StockRecordType | None = Query(
        None, alias="type", description="类型：in 入库 / out 出库"
    ),
    chemical_id: int | None = Query(None, ge=1, description="化学品 ID"),
    operator_id: int | None = Query(None, ge=1, description="操作人 ID"),
    operator_keyword: str | None = Query(None, max_length=50, description="操作人姓名 / 账号 / 学号工号，模糊匹配"),
    start_date: date | None = Query(None, description="开始日期，如 2026-10-01"),
    end_date: date | None = Query(None, description="结束日期，如 2026-10-31"),
    keyword: str | None = Query(None, max_length=100, description="瓶码 / 名称 / CAS 关键字"),
    db: Session = Depends(get_db),
):
    return stock_service.list_records(
        db,
        page=page,
        size=size,
        record_type=record_type,
        chemical_id=chemical_id,
        operator_id=operator_id,
        operator_keyword=operator_keyword,
        start_date=start_date,
        end_date=end_date,
        keyword=keyword,
    )
