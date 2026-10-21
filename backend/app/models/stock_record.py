"""
出入库记录表 ORM 模型
- 记录只增不改不删，作为库存变动的审计流水
- 入库：quantity = weight_after - 瓶.皮重，weight_before 为空
- 出库：quantity = weight_before - weight_after
"""
import enum
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    # 仅用于类型标注，避免循环导入
    from app.models.chemical import Chemical
    from app.models.chemical_bottle import ChemicalBottle
    from app.models.user import User


class StockRecordType(str, enum.Enum):
    """出入库类型"""
    IN = "in"    # 入库
    OUT = "out"  # 出库


class StockRecord(Base):
    __tablename__ = "stock_record"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, comment="主键")
    # chemical_id 是冗余字段：便于按品种统计，且与 bottle_id 同属一个品种
    chemical_id: Mapped[int] = mapped_column(
        ForeignKey("chemical.id"), index=True, comment="化学品 ID"
    )
    bottle_id: Mapped[int] = mapped_column(
        ForeignKey("chemical_bottle.id"), index=True, comment="试剂瓶 ID"
    )
    operator_id: Mapped[int] = mapped_column(
        ForeignKey("user.id"), index=True, comment="操作人 ID"
    )
    type: Mapped[StockRecordType] = mapped_column(
        Enum(StockRecordType, values_callable=lambda e: [m.value for m in e], name="stock_record_type"),
        comment="类型：in 入库 / out 出库",
    )
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), comment="入库净量 / 出库净用量(g)，必须 > 0"
    )
    weight_before: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="出库前毛重(g)；入库时为空"
    )
    weight_after: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="出库后毛重(g)；入库时为入库毛重"
    )
    before_stock: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), comment="操作前品种总库存(g)"
    )
    after_stock: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), comment="操作后品种总库存(g)"
    )
    purpose: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="用途 / 备注"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), index=True, comment="操作时间"
    )

    # 多对一关联，查询记录列表时用 joinedload / selectinload 预加载
    chemical: Mapped["Chemical"] = relationship()
    bottle: Mapped["ChemicalBottle"] = relationship()
    operator: Mapped["User"] = relationship()
