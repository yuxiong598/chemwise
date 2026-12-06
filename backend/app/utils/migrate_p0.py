"""
P0 迁移脚本（幂等）
- stock_record 增加 loss_weight、residual_weight
- 把 chemical.stock 的语义从“净量”改为“带瓶毛重”，迁移后按在库瓶重算一次
- 执行（在 backend 目录下）：python -m app.utils.migrate_p0
"""
from sqlalchemy import inspect, text

from app.core.database import SessionLocal, engine
from app.services import stock_service
from app.utils.init_db import create_tables


def _has_column(inspector, table: str, column: str) -> bool:
    return any(col["name"] == column for col in inspector.get_columns(table))


def migrate_columns() -> list[str]:
    """缺列才加，返回本次实际执行的 DDL 说明"""
    inspector = inspect(engine)
    applied: list[str] = []

    with engine.begin() as conn:
        if not _has_column(inspector, "stock_record", "loss_weight"):
            conn.execute(
                text(
                    "ALTER TABLE stock_record "
                    "ADD COLUMN loss_weight DECIMAL(10,4) NOT NULL DEFAULT 0 "
                    "COMMENT '未登记损耗(g)' AFTER quantity"
                )
            )
            applied.append("stock_record.loss_weight")

        if not _has_column(inspector, "stock_record", "residual_weight"):
            conn.execute(
                text(
                    "ALTER TABLE stock_record "
                    "ADD COLUMN residual_weight DECIMAL(10,4) NOT NULL DEFAULT 0 "
                    "COMMENT '空瓶残余核销(g)' AFTER loss_weight"
                )
            )
            applied.append("stock_record.residual_weight")

    return applied


def migrate() -> None:
    applied = migrate_columns()
    if applied:
        print("[migrate_p0] 已新增列：" + "、".join(applied))
    else:
        print("[migrate_p0] 列已存在，跳过 DDL")

    # 库存语义已改为带瓶毛重，统一按在库瓶重算一次
    create_tables()
    db = SessionLocal()
    try:
        result = stock_service.recalc_all_stocks(db)
        print(f"[migrate_p0] 库存重算完成：{len(result.items)} 个品种，变化 {result.changed} 个")
    finally:
        db.close()


if __name__ == "__main__":
    migrate()
