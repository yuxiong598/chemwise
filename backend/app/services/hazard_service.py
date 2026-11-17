from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.models.hazard_category import HazardCategory, chemical_hazard


def list_categories(db):
    return list(db.scalars(select(HazardCategory).order_by(HazardCategory.sort, HazardCategory.id)))


def resolve_categories(db, ids):
    ids = sorted(set(ids))
    if not ids:
        return []
    rows = list(db.scalars(select(HazardCategory).where(HazardCategory.id.in_(ids))
                           .order_by(HazardCategory.id).with_for_update()))
    if len(rows) != len(ids):
        raise HTTPException(400, '危险/管控分类不存在，请刷新后重新选择')
    return rows


def save_category(db, body, category_id=None):
    try:
        data = body.model_dump(exclude_unset=True)
        if category_id is None:
            if 'sort' not in data:
                from app.services.category_order import append_position
                data['sort'] = append_position(db, HazardCategory)
            category = HazardCategory(**data)
            db.add(category)
        else:
            category = db.scalar(select(HazardCategory).where(HazardCategory.id == category_id).with_for_update())
            if category is None:
                raise HTTPException(404, '危险/管控分类不存在')
            for field, value in data.items():
                setattr(category, field, value)
        db.commit()
        db.refresh(category)
        return category
    except IntegrityError:
        db.rollback()
        raise HTTPException(400, '危险/管控分类名称已存在') from None
    except Exception:
        db.rollback()
        raise


def delete_category(db, category_id):
    try:
        category = db.scalar(select(HazardCategory).where(HazardCategory.id == category_id).with_for_update())
        if category is None:
            raise HTTPException(404, '危险/管控分类不存在')
        if db.scalar(select(chemical_hazard.c.chemical_id).where(chemical_hazard.c.hazard_id == category_id).limit(1)) is not None:
            raise HTTPException(400, '该分类下存在化学品或其历史记录，不能删除')
        db.delete(category)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(400, '该分类正在使用，不能删除') from None
    except Exception:
        db.rollback()
        raise
