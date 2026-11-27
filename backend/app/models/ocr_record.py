"""标签识别任务、原始返回及人工确认结果；独立于库存事务。"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class OcrRecord(Base):
    __tablename__ = "ocr_record"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(36), unique=True)
    operator_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    chemical_id: Mapped[int | None] = mapped_column(ForeignKey("chemical.id"), nullable=True)
    image_path: Mapped[str] = mapped_column(String(255))
    image_hash: Mapped[str] = mapped_column(String(64))
    model_name: Mapped[str] = mapped_column(String(50))
    # 用字符串便于未来扩展状态；所有状态变更集中在服务层。
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    raw_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    parsed_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    confirmed_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_msg: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # 与队列超时使用同一应用时钟，避免测试库/部署数据库时区不同而误判超时。
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class TerminalOcrScope(Base):
    __tablename__ = "terminal_ocr_scope"

    record_id: Mapped[int] = mapped_column(ForeignKey("ocr_record.id", ondelete="CASCADE"), primary_key=True)
    verification_id: Mapped[str] = mapped_column(String(64), index=True)
