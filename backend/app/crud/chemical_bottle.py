"""
试剂瓶表的数据库读写操作（只做增删改查，不含业务判断）
"""
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.chemical_bottle import BottleStatus, ChemicalBottle


def get_bottle_by_no(
    db: Session, bottle_no: str, *, for_update: bool = False
) -> ChemicalBottle | None:
    """按瓶号查询；for_update=True 时加行锁，用于入库/出库事务"""
    stmt = select(ChemicalBottle).where(ChemicalBottle.bottle_no == bottle_no)
    if for_update:
        # 入库时只需要锁瓶行，所属化学品已单独加锁，不在同一条语句里预加载
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    else:
        stmt = stmt.options(selectinload(ChemicalBottle.chemical))
    return db.scalar(stmt)


def get_bottle_for_update(db: Session, bottle_id: int, chemical_id: int) -> ChemicalBottle | None:
    stmt = (
        select(ChemicalBottle)
        .where(ChemicalBottle.id == bottle_id, ChemicalBottle.chemical_id == chemical_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return db.scalar(stmt)


def list_bottles(
    db: Session,
    chemical_id: int,
    status: BottleStatus | None = None,
    laboratory_id: int | None = None,
) -> list[ChemicalBottle]:
    """查询某个化学品下的瓶，可按状态筛选"""
    stmt = (
        select(ChemicalBottle)
        .options(selectinload(ChemicalBottle.chemical))
        .where(ChemicalBottle.chemical_id == chemical_id, ChemicalBottle.is_deleted.is_(False))
    )
    if status is not None:
        stmt = stmt.where(ChemicalBottle.status == status)
    if laboratory_id is not None:
        stmt = stmt.where(ChemicalBottle.laboratory_id == laboratory_id)
    stmt = stmt.order_by(ChemicalBottle.status, ChemicalBottle.bottle_no)
    return list(db.scalars(stmt))
