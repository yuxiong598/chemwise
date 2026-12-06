from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import case, func, insert, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.chemical import Chemical
from app.models.chemical_bottle import STOCKED_BOTTLE_STATUSES, ChemicalBottle
from app.models.laboratory_stock import LaboratoryStock


def initialize_laboratory_stocks(bind) -> None:
    """首次启动时一次性从瓶明细回填，后续启动保留现有汇总。"""
    table = LaboratoryStock.__table__
    with bind.begin() as db:
        if db.scalar(select(table.c.laboratory_id).limit(1)) is not None:
            return
        totals = (
            select(
                ChemicalBottle.laboratory_id,
                ChemicalBottle.chemical_id,
                func.sum(case((ChemicalBottle.status.in_(STOCKED_BOTTLE_STATUSES), ChemicalBottle.current_weight), else_=0)),
                func.count(),
            )
            .where(ChemicalBottle.laboratory_id.is_not(None), ChemicalBottle.is_deleted.is_(False))
            .group_by(ChemicalBottle.laboratory_id, ChemicalBottle.chemical_id)
        )
        db.execute(insert(table).from_select(["laboratory_id", "chemical_id", "stock", "bottle_count"], totals))


def lock_laboratory_stock(db: Session, chemical_id: int, laboratory_id: int | None, *, create: bool = False) -> LaboratoryStock | None:
    """在已锁定品种后取得当前汇总，首次入库允许新建。"""
    if laboratory_id is None:
        return None
    key = (laboratory_id, chemical_id)
    if create and db.get(LaboratoryStock, key) is None:
        values = {"laboratory_id": laboratory_id, "chemical_id": chemical_id}
        # 等待品种锁前建立的快照可能看不到刚创建的汇总，插入时保留已存在的行。
        if db.get_bind().dialect.name == "mysql":
            statement = mysql_insert(LaboratoryStock).values(**values)
            db.execute(statement.on_duplicate_key_update(stock=LaboratoryStock.stock))
        else:
            db.execute(sqlite_insert(LaboratoryStock).values(**values).on_conflict_do_nothing())

    stock = db.get(LaboratoryStock, key, with_for_update=True, populate_existing=True)
    if stock is None:
        raise HTTPException(409, "缺少实验室库存汇总，请先按瓶重算库存")
    return stock


def change_stock(chemical: Chemical, summary: LaboratoryStock | None, delta: Decimal, *, bottle_delta: int = 0) -> None:
    chemical.stock += delta
    if summary is not None:
        summary.stock += delta
        summary.bottle_count += bottle_delta


def stocked_weight(bottle: ChemicalBottle) -> Decimal:
    return bottle.current_weight if bottle.status in STOCKED_BOTTLE_STATUSES else Decimal("0")


def rebuild_stock_totals(db: Session, chemicals: Sequence[Chemical]) -> dict[tuple[int, int], Decimal]:
    """重算一批已锁定品种的全局和实验室库存，返回有瓶的实验室余额。"""
    chemical_ids = [chemical.id for chemical in chemicals]
    global_weights = defaultdict(Decimal)
    laboratory_weights = defaultdict(Decimal)
    bottle_counts = defaultdict(int)
    bottles = db.execute(
        select(ChemicalBottle.chemical_id, ChemicalBottle.laboratory_id, ChemicalBottle.status, ChemicalBottle.current_weight)
        .where(ChemicalBottle.chemical_id.in_(chemical_ids), ChemicalBottle.is_deleted.is_(False))
        .with_for_update()
        .execution_options(yield_per=500)
    )
    for chemical_id, laboratory_id, status, current_weight in bottles:
        weight = current_weight if status in STOCKED_BOTTLE_STATUSES else Decimal("0")
        global_weights[chemical_id] += weight
        if laboratory_id is not None:
            key = (laboratory_id, chemical_id)
            laboratory_weights[key] += weight
            bottle_counts[key] += 1

    summaries = db.scalars(
        select(LaboratoryStock).where(LaboratoryStock.chemical_id.in_(chemical_ids))
        .with_for_update().execution_options(populate_existing=True)
    )
    for summary in summaries:
        key = (summary.laboratory_id, summary.chemical_id)
        summary.stock = laboratory_weights.get(key, Decimal("0"))
        summary.bottle_count = bottle_counts.pop(key, 0)
    db.add_all([
        LaboratoryStock(laboratory_id=lab_id, chemical_id=chemical_id, stock=laboratory_weights[(lab_id, chemical_id)], bottle_count=count)
        for (lab_id, chemical_id), count in bottle_counts.items()
    ])
    for chemical in chemicals:
        chemical.stock = global_weights[chemical.id]
    return laboratory_weights
