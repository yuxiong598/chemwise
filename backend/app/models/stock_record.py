"""
出入库记录表 ORM 模型
- 记录只增不改不删，作为库存变动的审计流水
- 库存统一按带瓶毛重：入库 quantity = 入库毛重；出库 quantity = 前毛重 - 后毛重
- 出库时 loss_weight 记录未登记损耗，residual_weight 记录空瓶残余核销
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

    laboratory_id: Mapped[int | None] = mapped_column(ForeignKey("laboratory.id"), index=True)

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
        Numeric(10, 4), comment="入库带瓶质量 / 出库带瓶差值(g)，未使用归还可为 0"
    )
    # 未登记损耗 = 瓶记录毛重 - 实际出库前毛重；正数表示损耗，负数表示瓶变重（吸潮等）
    loss_weight: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0"), server_default="0", comment="未登记损耗(g)"
    )
    # 空瓶置 empty 时，把瓶内剩余的带瓶质量一次性核销
    residual_weight: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0"), server_default="0", comment="空瓶残余核销(g)"
    )
    weight_before: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="出库前带瓶毛重(g)；入库时为空"
    )
    weight_after: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 4), nullable=True, comment="出库后带瓶毛重(g)；入库时为入库毛重"
    )
    before_stock: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), comment="操作前品种带瓶总库存(g)"
    )
    after_stock: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), comment="操作后品种带瓶总库存(g)"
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
