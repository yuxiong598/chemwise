"""
出入库记录表的数据库读写操作（只做增删改查，不含业务判断）
"""
from sqlalchemy.orm import Session

from app.models.stock_record import StockRecord


def create_record(db: Session, data: dict) -> StockRecord:
    """插入一条出入库流水（由调用方负责事务提交）"""
    record = StockRecord(**data)
    db.add(record)
    db.flush()
    return record
