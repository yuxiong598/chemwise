from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LaboratoryStock(Base):
    """实验室按品种的账面毛重和未删除瓶数。"""

    __tablename__ = "laboratory_stock"

    laboratory_id: Mapped[int] = mapped_column(ForeignKey("laboratory.id", ondelete="CASCADE"), primary_key=True)
    chemical_id: Mapped[int] = mapped_column(ForeignKey("chemical.id"), primary_key=True, index=True)
    stock: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal("0"), server_default="0")
    bottle_count: Mapped[int] = mapped_column(default=0, server_default="0")
