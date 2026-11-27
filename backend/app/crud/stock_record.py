"""
出入库记录表的数据库读写操作（只做查询，不含业务判断）
"""
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.chemical import Chemical
from app.models.chemical_bottle import ChemicalBottle
from app.models.stock_record import StockRecord, StockRecordType
from app.models.user import User


def create_record(db: Session, data: dict) -> StockRecord:
    """插入一条出入库流水（由调用方负责事务提交）"""
    record = StockRecord(**data)
    db.add(record)
    db.flush()
    return record


def _build_query(
    *,
    record_type: StockRecordType | None = None,
    chemical_id: int | None = None,
    operator_id: int | None = None,
    operator_keyword: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
    laboratory_id: int | None = None,
):
    """按筛选条件构造查询；keyword 会连接化学品与瓶表"""
    stmt = select(StockRecord)
    conditions = []
    if laboratory_id is not None:
        conditions.append(StockRecord.laboratory_id == laboratory_id)

    if record_type is not None:
        conditions.append(StockRecord.type == record_type)
    if chemical_id is not None:
        conditions.append(StockRecord.chemical_id == chemical_id)
    if operator_id is not None:
        conditions.append(StockRecord.operator_id == operator_id)
    if operator_keyword:
        # 不限制账号状态，禁用人员的历史日志仍应能检索；通配符按字面匹配。
        stmt = stmt.join(User, User.id == StockRecord.operator_id)
        conditions.append(or_(*(column.contains(operator_keyword, autoescape=True) for column in
                               (User.real_name, User.username, User.user_no))))

    # 日期按自然日计算：start 当天 00:00，end 次日 00:00（不含）
    if start_date is not None:
        conditions.append(
            StockRecord.created_at >= datetime.combine(start_date, time.min)
        )
    if end_date is not None:
        conditions.append(
            StockRecord.created_at
            < datetime.combine(end_date + timedelta(days=1), time.min)
        )

    if keyword:
        like = f"%{keyword}%"
        stmt = stmt.join(Chemical, Chemical.id == StockRecord.chemical_id).join(
            ChemicalBottle, ChemicalBottle.id == StockRecord.bottle_id
        )
        conditions.append(
            or_(
                Chemical.chinese_name.like(like),
                Chemical.english_name.like(like),
                Chemical.cas_no.like(like),
                ChemicalBottle.bottle_no.like(like),
            )
        )

    if conditions:
        stmt = stmt.where(*conditions)
    return stmt


def _with_relations(stmt):
    """预加载化学品、瓶、操作人，避免逐行查询"""
    return stmt.options(
        selectinload(StockRecord.chemical),
        selectinload(StockRecord.bottle),
        selectinload(StockRecord.operator),
    )


def list_records(
    db: Session,
    *,
    page: int,
    size: int,
    record_type: StockRecordType | None = None,
    chemical_id: int | None = None,
    operator_id: int | None = None,
    operator_keyword: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
    laboratory_id: int | None = None,
) -> tuple[list[StockRecord], int]:
    """分页查询，返回 (当前页数据, 总条数)"""
    stmt = _build_query(
        record_type=record_type,
        chemical_id=chemical_id,
        operator_id=operator_id,
        operator_keyword=operator_keyword,
        start_date=start_date,
        end_date=end_date,
        keyword=keyword,
        laboratory_id=laboratory_id,
    )
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))

    stmt = (
        _with_relations(stmt)
        .order_by(StockRecord.created_at.desc(), StockRecord.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return list(db.scalars(stmt)), total


def list_all_records(
    db: Session,
    *,
    record_type: StockRecordType | None = None,
    chemical_id: int | None = None,
    operator_id: int | None = None,
    operator_keyword: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
    record_ids: list[int] | None = None,
    laboratory_id: int | None = None,
) -> list[StockRecord]:
    """导出用：取筛选条件或明确 ID 范围内的记录，不分页。"""
    stmt = _build_query(
        record_type=record_type,
        chemical_id=chemical_id,
        operator_id=operator_id,
        operator_keyword=operator_keyword,
        start_date=start_date,
        end_date=end_date,
        keyword=keyword,
        laboratory_id=laboratory_id,
    )
    if record_ids is not None:
        stmt = stmt.where(StockRecord.id.in_(record_ids))
    stmt = _with_relations(stmt).order_by(
        StockRecord.created_at.desc(), StockRecord.id.desc()
    )
    return list(db.scalars(stmt))
