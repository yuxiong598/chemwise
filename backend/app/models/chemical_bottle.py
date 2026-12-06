"""
试剂瓶表 ORM 模型
- 一个化学品（品种）可以有多个物理瓶，每瓶用瓶身自带的企业内部条码唯一标识
- 实验室空瓶不复用：瓶号一旦入库，再次入库会被拒绝
- 库存按带瓶毛重计算；净量 = current_weight - tare_weight 仅供台账参考
"""
import enum
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Numeric, String, false, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    # 仅用于类型标注，避免与 chemical.py 循环导入
    from app.models.chemical import Chemical


class BottleStatus(str, enum.Enum):
    """试剂瓶状态"""
    IN_STOCK = "in_stock"    # 在库
    BORROWED = "borrowed"    # 领用中，待归还结算
    EMPTY = "empty"          # 已用完（空瓶不复用）
    SCRAPPED = "scrapped"    # 已报废


STOCKED_BOTTLE_STATUSES = (BottleStatus.IN_STOCK, BottleStatus.BORROWED)


class ChemicalBottle(Base):
    __tablename__ = "chemical_bottle"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, comment="主键")
    bottle_no: Mapped[str] = mapped_column(
        String(50), unique=True, index=True, comment="瓶身企业内码（条码下方数字）"
    )
    chemical_id: Mapped[int] = mapped_column(
        ForeignKey("chemical.id"), index=True, comment="所属化学品 ID"
    )
    laboratory_id: Mapped[int | None] = mapped_column(ForeignKey("laboratory.id"), index=True)
    tare_weight: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0"), server_default="0", comment="皮重(g)"
    )
    initial_weight: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), comment="最近一次入库毛重(g)"
    )
    current_weight: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), comment="当前毛重(g)，每次出库后更新"
    )
    status: Mapped[BottleStatus] = mapped_column(
        # values_callable：数据库里存 'in_stock'，而不是枚举名 'IN_STOCK'
        Enum(BottleStatus, values_callable=lambda e: [m.value for m in e], name="bottle_status"),
        default=BottleStatus.IN_STOCK,
        server_default=BottleStatus.IN_STOCK.value,
        index=True,
        comment="状态：in_stock 在库 / borrowed 领用中 / empty 已用完 / scrapped 已报废",
    )
    remark: Mapped[str | None] = mapped_column(String(255), nullable=True, comment="备注")
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        onupdate=func.now(),
        comment="更新时间",
    )

    # 多对一：所属化学品品种
    chemical: Mapped["Chemical"] = relationship(back_populates="bottles")

    @property
    def net_weight(self) -> Decimal:
        """当前净量(g) = 当前毛重 - 皮重，最小为 0"""
        return max(self.current_weight - self.tare_weight, Decimal("0"))

    @property
    def chemical_name(self) -> str | None:
        """所属化学品中文名（响应模型用，便于前端直接展示）"""
        return self.chemical.chinese_name if self.chemical else None

    @property
    def cas_no(self) -> str | None:
        """所属化学品 CAS 号（响应模型用）"""
        return self.chemical.cas_no if self.chemical else None
