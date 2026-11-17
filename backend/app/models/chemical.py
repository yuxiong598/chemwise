"""
化学品表 ORM 模型
"""
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.chemical_category import ChemicalCategory
from app.models.hazard_category import HazardCategory, chemical_hazard

if TYPE_CHECKING:
    # 仅用于类型标注；运行时由 SQLAlchemy 按类名解析，避免循环导入
    from app.models.chemical_bottle import ChemicalBottle


class Chemical(Base):
    __tablename__ = "chemical"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, comment="主键")
    chinese_name: Mapped[str] = mapped_column(String(100), comment="中文名")
    english_name: Mapped[str | None] = mapped_column(String(200), nullable=True, comment="英文名")
    # CAS 号不设唯一：同一试剂可有不同规格/纯度，且软删除记录仍在表中；重复校验放在业务层
    cas_no: Mapped[str | None] = mapped_column(
        String(30), nullable=True, index=True, comment="CAS 号"
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("chemical_category.id"), comment="分类 ID"
    )
    specification: Mapped[str | None] = mapped_column(
        String(50), nullable=True, comment="规格，如 500mL、500g"
    )
    purity: Mapped[str | None] = mapped_column(
        String(30), nullable=True, comment="纯度，如 AR、GR、CP、99.5%"
    )
    unit: Mapped[str] = mapped_column(
        String(20), default="g", server_default="g", comment="库存单位，当前统一为 g"
    )
    # 带瓶账面库存 = 在库及领用中瓶的上次结算毛重之和；领用中的实际消耗待归还结算。
    stock: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0"), server_default="0", comment="当前带瓶总库存(g)"
    )
    min_stock: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), default=Decimal("0"), server_default="0", comment="最低带瓶库存(g)，低于此值预警"
    )
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="0", comment="软删除：0 正常 1 已删除"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        onupdate=func.now(),
        comment="更新时间",
    )

    # 多对一：所属分类（只读关联，用于返回分类名）
    category: Mapped[ChemicalCategory] = relationship()
    hazard_categories: Mapped[list[HazardCategory]] = relationship(
        secondary=chemical_hazard, lazy='selectin', order_by=(HazardCategory.sort, HazardCategory.id))

    @property
    def hazard_category_ids(self) -> list[int]:
        return [category.id for category in self.hazard_categories]

    # 一对多：该品种下的所有瓶；查询台账时用 selectinload 预加载
    bottles: Mapped[list["ChemicalBottle"]] = relationship(back_populates="chemical")

    @property
    def category_name(self) -> str | None:
        return self.category.name if self.category else None

    @property
    def is_low_stock(self) -> bool:
        """当前库存低于最低库存时预警"""
        return self.stock < self.min_stock
