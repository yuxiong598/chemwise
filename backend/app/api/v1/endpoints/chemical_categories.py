"""
化学品分类接口：查询所有登录用户可用，增删改仅管理员
"""
from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import authenticated_session, require_admin
from app.core.database import get_db
from app.crud import chemical_category as category_crud
from app.schemas.chemical_category import CategoryCreate, CategoryOut, CategoryUpdate, CategoryOrder
from app.models.chemical_category import ChemicalCategory
from app.services.category_order import reorder_categories
from app.services import chemical_service

router = APIRouter()


@router.put('/order', response_model=list[CategoryOut], summary='拖拽调整种类分类顺序', dependencies=[Depends(require_admin)])
def reorder(body: CategoryOrder, db: Session = Depends(get_db)):
    return reorder_categories(db, ChemicalCategory, body)


@router.get(
    "",
    response_model=list[CategoryOut],
    summary="分类列表（按排序值升序）",
    dependencies=[Depends(authenticated_session)],
)
def list_categories(db: Session = Depends(get_db)):
    return category_crud.list_categories(db)


@router.post(
    "",
    response_model=CategoryOut,
    status_code=status.HTTP_201_CREATED,
    summary="新增分类",
    dependencies=[Depends(require_admin)],
)
def create_category(body: CategoryCreate, db: Session = Depends(get_db)):
    return chemical_service.create_category(db, body)


@router.put(
    "/{category_id}",
    response_model=CategoryOut,
    summary="修改分类",
    dependencies=[Depends(require_admin)],
)
def update_category(category_id: int, body: CategoryUpdate, db: Session = Depends(get_db)):
    return chemical_service.update_category(db, category_id, body)


@router.delete(
    "/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除分类（分类下有化学品时不能删除）",
    dependencies=[Depends(require_admin)],
)
def delete_category(category_id: int, db: Session = Depends(get_db)):
    chemical_service.delete_category(db, category_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
