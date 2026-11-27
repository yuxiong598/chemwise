"""持久化领用单：同一瓶最多一张未归还单，结束后保留历史。"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ChemicalLoan(Base):
    __tablename__ = "chemical_loan"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(36), unique=True)
    chemical_id: Mapped[int] = mapped_column(ForeignKey("chemical.id"), index=True)
    bottle_id: Mapped[int] = mapped_column(ForeignKey("chemical_bottle.id"), index=True)
    laboratory_id: Mapped[int | None] = mapped_column(ForeignKey("laboratory.id"), index=True)
    # 归还时置 NULL。MySQL 的唯一索引允许多个 NULL，历史单不占用瓶子。
    active_bottle_id: Mapped[int | None] = mapped_column(ForeignKey("chemical_bottle.id"), unique=True, nullable=True)
    borrower_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    returned_by_id: Mapped[int | None] = mapped_column(ForeignKey("user.id"), nullable=True)
    weight_before: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    weight_after: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    is_empty: Mapped[bool] = mapped_column(Boolean, default=False)
    purpose: Mapped[str | None] = mapped_column(String(255), nullable=True)
    return_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stock_record_id: Mapped[int | None] = mapped_column(ForeignKey("stock_record.id"), nullable=True, unique=True)
    borrowed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
