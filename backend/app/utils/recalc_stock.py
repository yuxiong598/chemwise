"""
按在库瓶重算库存（带瓶毛重）
- 执行（在 backend 目录下）：python -m app.utils.recalc_stock
"""
from app.core.database import SessionLocal
from app.services import stock_service
from app.utils.init_db import create_tables


def recalc_all() -> None:
    create_tables()
    db = SessionLocal()
    try:
        result = stock_service.recalc_all_stocks(db)
        for item in result.items:
            if item.diff != 0:
                print(
                    f"[recalc_stock] {item.chemical_id} {item.chinese_name}: "
                    f"{item.old_stock:.4f} -> {item.new_stock:.4f}（差异 {item.diff:+.4f} g）"
                )
        print(f"[recalc_stock] 完成：{len(result.items)} 个品种，变化 {result.changed} 个")
    finally:
        db.close()


if __name__ == "__main__":
    recalc_all()
