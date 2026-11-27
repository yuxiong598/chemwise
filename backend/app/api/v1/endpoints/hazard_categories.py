from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session
from app.api.deps import authenticated_session, require_admin
from app.core.database import get_db
from app.schemas.chemical_category import CategoryCreate, CategoryUpdate, CategoryOut, CategoryOrder
from app.models.hazard_category import HazardCategory
from app.services.category_order import reorder_categories
from app.services import hazard_service

router = APIRouter()


@router.put('/order', response_model=list[CategoryOut], dependencies=[Depends(require_admin)])
def reorder(body: CategoryOrder, db: Session = Depends(get_db)):
    return reorder_categories(db, HazardCategory, body)


@router.get('', response_model=list[CategoryOut], dependencies=[Depends(authenticated_session)])
def list_categories(db: Session = Depends(get_db)):
    return hazard_service.list_categories(db)


@router.post('', response_model=CategoryOut, status_code=201, dependencies=[Depends(require_admin)])
def create_category(body: CategoryCreate, db: Session = Depends(get_db)):
    return hazard_service.save_category(db, body)


@router.put('/{category_id}', response_model=CategoryOut, dependencies=[Depends(require_admin)])
def update_category(category_id: int, body: CategoryUpdate, db: Session = Depends(get_db)):
    return hazard_service.save_category(db, body, category_id)


@router.delete('/{category_id}', status_code=204, dependencies=[Depends(require_admin)])
def delete_category(category_id: int, db: Session = Depends(get_db)):
    hazard_service.delete_category(db, category_id)
    return Response(status_code=204)
