"""
化学品接口：查询所有登录用户可用，增删改仅管理员
"""
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import laboratory_access, laboratory_read_access, require_admin
from app.core.database import get_db
from app.models.chemical_bottle import BottleStatus
from app.schemas.bottle import BottleOut, BottleUpdate
from app.schemas.chemical import ChemicalCreate, ChemicalOut, ChemicalPage, ChemicalUpdate
from app.schemas.stock import StockCheckOut, StockRecalcAllOut, StockRecalcOut
from app.services import chemical_service, stock_service
from app.services.laboratory_service import LaboratoryAccess

router = APIRouter()


@router.get(
    "",
    response_model=ChemicalPage,
    summary="化学品分页查询",
)
def list_chemicals(
    page: int = Query(1, ge=1, description="页码，从 1 开始"),
    size: int = Query(10, ge=1, le=100, description="每页条数"),
    keyword: str | None = Query(None, max_length=100, description="关键字：中文名 / 英文名 / CAS 号"),
    category_id: int | None = Query(None, description="分类 ID"),
    low_stock: bool | None = Query(None, description="true 只看低库存，false 只看库存正常"),
    hazard_category_ids: list[int] | None = Query(None, description='危险/管控分类，多选任一匹配'),
    inventory_only: bool = False,
    db: Session = Depends(get_db),
    access: LaboratoryAccess = Depends(laboratory_read_access),
):
    return chemical_service.list_chemicals(
        db, page=page, size=size, keyword=keyword, category_id=category_id, low_stock=low_stock,
        hazard_category_ids=hazard_category_ids, laboratory_id=access.laboratory_id, inventory_only=inventory_only,
    )


@router.get(
    "/{chemical_id}",
    response_model=ChemicalOut,
    summary="化学品详情",
)
def get_chemical(chemical_id: int, db: Session = Depends(get_db), access: LaboratoryAccess = Depends(laboratory_read_access)):
    return chemical_service.get_chemical_in_scope(db, chemical_id, access.laboratory_id)


@router.get(
    "/{chemical_id}/bottles",
    response_model=list[BottleOut],
    summary="某化学品的试剂瓶列表",
)
def list_bottles(
    chemical_id: int,
    bottle_status: BottleStatus | None = Query(
        None, alias="status", description="按状态筛选：in_stock / borrowed / empty / scrapped"
    ),
    db: Session = Depends(get_db),
    access: LaboratoryAccess = Depends(laboratory_read_access),
):
    return stock_service.list_bottles(db, chemical_id, bottle_status, laboratory_id=access.laboratory_id)


@router.patch(
    "/{chemical_id}/bottles/{bottle_id}",
    response_model=BottleOut,
    summary="修改试剂瓶并同步库存",
    dependencies=[Depends(require_admin)],
)
def update_bottle(
    chemical_id: int, bottle_id: int, body: BottleUpdate, db: Session = Depends(get_db),
    access: LaboratoryAccess = Depends(laboratory_access),
):
    return stock_service.update_bottle(db, chemical_id, bottle_id, body, laboratory_id=access.laboratory_id)


@router.delete(
    "/{chemical_id}/bottles/{bottle_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除试剂瓶并同步库存",
    dependencies=[Depends(require_admin)],
)
def delete_bottle(chemical_id: int, bottle_id: int, db: Session = Depends(get_db),
                  access: LaboratoryAccess = Depends(laboratory_access)):
    stock_service.delete_bottle(db, chemical_id, bottle_id, laboratory_id=access.laboratory_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{chemical_id}/stock-check",
    response_model=StockCheckOut,
    summary="库存对账：缓存库存 vs 按瓶汇总（带瓶质量）",
)
def stock_check(chemical_id: int, db: Session = Depends(get_db), access: LaboratoryAccess = Depends(laboratory_read_access)):
    return stock_service.get_stock_check(db, chemical_id, laboratory_id=access.laboratory_id)


@router.post(
    "/recalc-stock",
    response_model=StockRecalcAllOut,
    summary="按在库瓶重算全部品种库存（仅管理员）",
    dependencies=[Depends(require_admin)],
)
def recalc_all_stocks(db: Session = Depends(get_db)):
    return stock_service.recalc_all_stocks(db)


@router.post(
    "/{chemical_id}/recalc-stock",
    response_model=StockRecalcOut,
    summary="按在库瓶重算单个品种库存（仅管理员）",
    dependencies=[Depends(require_admin)],
)
def recalc_stock(chemical_id: int, db: Session = Depends(get_db), access: LaboratoryAccess = Depends(laboratory_access)):
    return stock_service.recalc_stock(db, chemical_id, laboratory_id=access.laboratory_id)


@router.post(
    "",
    response_model=ChemicalOut,
    status_code=status.HTTP_201_CREATED,
    summary="新增化学品（库存从 0 开始）",
    dependencies=[Depends(require_admin)],
)
def create_chemical(body: ChemicalCreate, db: Session = Depends(get_db)):
    return chemical_service.create_chemical(db, body)


@router.put(
    "/{chemical_id}",
    response_model=ChemicalOut,
    summary="修改化学品（不能修改库存）",
    dependencies=[Depends(require_admin)],
)
def update_chemical(chemical_id: int, body: ChemicalUpdate, db: Session = Depends(get_db)):
    return chemical_service.update_chemical(db, chemical_id, body)


@router.delete(
    "/{chemical_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除化学品（软删除）",
    dependencies=[Depends(require_admin)],
)
def delete_chemical(chemical_id: int, db: Session = Depends(get_db)):
    chemical_service.delete_chemical(db, chemical_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
