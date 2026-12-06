"""
化学品分类 / 化学品业务逻辑：存在性校验、重名 / 重复校验、删除限制
"""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.crud import chemical as chemical_crud
from app.crud import chemical_category as category_crud
from app.models.chemical import Chemical
from app.models.chemical_category import ChemicalCategory
from app.models.chemical_bottle import ChemicalBottle, BottleStatus
from app.models.laboratory_stock import LaboratoryStock
from app.schemas.chemical import (
    ChemicalCreate,
    ChemicalOut,
    ChemicalPage,
    ChemicalUpdate,
)
from app.schemas.chemical_category import CategoryCreate, CategoryUpdate
from app.services import hazard_service


def _bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


# ==================== 化学品分类 ====================

def get_category_or_404(db: Session, category_id: int) -> ChemicalCategory:
    category = category_crud.get_category(db, category_id)
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分类不存在")
    return category


def create_category(db: Session, body: CategoryCreate) -> ChemicalCategory:
    if category_crud.get_category_by_name(db, body.name):
        raise _bad_request("分类名称已存在")
    return category_crud.create_category(db, name=body.name, sort=body.sort if 'sort' in body.model_fields_set else None)


def update_category(db: Session, category_id: int, body: CategoryUpdate) -> ChemicalCategory:
    category = get_category_or_404(db, category_id)
    data = body.model_dump(exclude_unset=True)
    if "name" in data:
        same_name = category_crud.get_category_by_name(db, data["name"])
        if same_name and same_name.id != category_id:
            raise _bad_request("分类名称已存在")
    return category_crud.update_category(db, category, data)


def delete_category(db: Session, category_id: int) -> None:
    category = get_category_or_404(db, category_id)
    # 分类下有化学品（含已删除的历史记录）时不允许删除
    if chemical_crud.count_by_category(db, category_id) > 0:
        raise _bad_request("该分类下存在化学品或其历史记录，不能删除")
    category_crud.delete_category(db, category)


# ==================== 化学品 ====================

def get_chemical_or_404(db: Session, chemical_id: int, *, for_update: bool = False) -> Chemical:
    lookup = chemical_crud.get_chemical_for_update if for_update else chemical_crud.get_chemical
    chemical = lookup(db, chemical_id)
    if chemical is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="化学品不存在")
    return chemical


def _check_duplicate(
    db: Session,
    cas_no: str | None,
    specification: str | None,
    purity: str | None,
    exclude_id: int | None = None,
    *,
    duplicate_message: str = "已存在相同 CAS 号、规格、纯度的化学品",
) -> None:
    """未删除记录中「CAS 号 + 规格 + 纯度」不可重复；没有 CAS 号时不校验"""
    if not cas_no:
        return
    if chemical_crud.exists_duplicate(
        db, cas_no=cas_no, specification=specification, purity=purity, exclude_id=exclude_id
    ):
        raise _bad_request(duplicate_message)


def list_chemicals(
    db: Session,
    *,
    page: int,
    size: int,
    keyword: str | None,
    category_id: int | None,
    low_stock: bool | None,
    hazard_category_ids: list[int] | None = None,
    laboratory_id: int | None = None,
    inventory_only: bool = False,
) -> ChemicalPage:
    keyword = keyword.strip() if keyword else None
    items, total = chemical_crud.list_chemicals(
        db, page=page, size=size, keyword=keyword, category_id=category_id, low_stock=low_stock,
        hazard_category_ids=hazard_category_ids, laboratory_id=laboratory_id, inventory_only=inventory_only,
    )
    return ChemicalPage(
        items=[chemical_with_stock(chemical, stock) for chemical, stock in items],
        total=total,
        page=page,
        size=size,
    )


def chemical_with_stock(chemical, stock) -> ChemicalOut:
    return ChemicalOut.model_validate(chemical).model_copy(
        update={"stock": float(stock), "is_low_stock": stock < chemical.min_stock}
    )


def get_chemical_in_scope(db: Session, chemical_id: int, laboratory_id: int | None) -> ChemicalOut:
    chemical = get_chemical_or_404(db, chemical_id)
    if laboratory_id is None:
        return ChemicalOut.model_validate(chemical)
    summary = db.get(LaboratoryStock, (laboratory_id, chemical_id))
    return chemical_with_stock(chemical, summary.stock if summary is not None else 0)


def create_chemical(db: Session, body: ChemicalCreate) -> Chemical:
    get_category_or_404(db, body.category_id)
    _check_duplicate(db, body.cas_no, body.specification, body.purity)
    return chemical_crud.create_chemical(db, chemical_create_data(db, body))


def chemical_create_data(db: Session, body: ChemicalCreate) -> dict:
    data = body.model_dump()
    data['hazard_categories'] = hazard_service.resolve_categories(db, data.pop('hazard_category_ids'))
    return data


def update_chemical(db: Session, chemical_id: int, body: ChemicalUpdate) -> Chemical:
    chemical = get_chemical_or_404(db, chemical_id)
    data = body.model_dump(exclude_unset=True)
    if 'hazard_category_ids' in data:
        data['hazard_categories'] = hazard_service.resolve_categories(db, data.pop('hazard_category_ids'))
    if "category_id" in data:
        get_category_or_404(db, data["category_id"])
    # 用「修改后」的值做重复校验
    _check_duplicate(
        db,
        data.get("cas_no", chemical.cas_no),
        data.get("specification", chemical.specification),
        data.get("purity", chemical.purity),
        exclude_id=chemical_id,
    )
    return chemical_crud.update_chemical(db, chemical, data)


def delete_chemical(db: Session, chemical_id: int) -> None:
    chemical = chemical_crud.get_chemical_for_update(db, chemical_id)
    if chemical is None:
        raise HTTPException(404, '化学品不存在')
    borrowed_bottle = db.scalar(
        select(ChemicalBottle.id).where(
            ChemicalBottle.chemical_id == chemical_id,
            ChemicalBottle.status == BottleStatus.BORROWED,
        ).limit(1).with_for_update()
    )
    if borrowed_bottle is not None:
        raise _bad_request('该品种还有未归还的瓶，请完成归还后再删除')
    chemical_crud.soft_delete_chemical(db, chemical)
