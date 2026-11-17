"""
化学品分类表的数据库读写操作（只做增删改查，不含业务判断）
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.chemical_category import ChemicalCategory


def get_category(db: Session, category_id: int) -> ChemicalCategory | None:
    return db.get(ChemicalCategory, category_id)


def get_category_by_name(db: Session, name: str) -> ChemicalCategory | None:
    return db.scalar(select(ChemicalCategory).where(ChemicalCategory.name == name))


def list_categories(db: Session) -> list[ChemicalCategory]:
    stmt = select(ChemicalCategory).order_by(ChemicalCategory.sort, ChemicalCategory.id)
    return list(db.scalars(stmt))


def create_category(db: Session, *, name: str, sort: int | None = None) -> ChemicalCategory:
    if sort is None:
        from app.services.category_order import append_position
        sort = append_position(db, ChemicalCategory)
    category = ChemicalCategory(name=name, sort=sort)
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


def update_category(db: Session, category: ChemicalCategory, data: dict) -> ChemicalCategory:
    for field, value in data.items():
        setattr(category, field, value)
    db.commit()
    db.refresh(category)
    return category


def delete_category(db: Session, category: ChemicalCategory) -> None:
    db.delete(category)
    db.commit()
