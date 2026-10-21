"""
化学品表 ORM 模型
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.chemical_category import ChemicalCategory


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
    unit: Mapped[str] = mapped_column(String(20), comment="单位：瓶 / g / mL 等")
    # 当前库存只能通过出入库修改，新建时固定为 0
    stock: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0"), server_default="0", comment="当前库存"
    )
    min_stock: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), default=Decimal("0"), server_default="0", comment="最低库存，低于此值预警"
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

    @property
    def category_name(self) -> str | None:
        return self.category.name if self.category else None

    @property
    def is_low_stock(self) -> bool:
        """当前库存低于最低库存时预警"""
        return self.stock < self.min_stock
