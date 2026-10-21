"""
化学品分类表 ORM 模型
"""
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ChemicalCategory(Base):
    __tablename__ = "chemical_category"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, comment="主键")
    name: Mapped[str] = mapped_column(String(50), unique=True, comment="分类名")
    sort: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0", comment="排序值，越小越靠前"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
