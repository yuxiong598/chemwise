from datetime import datetime
from enum import Enum

from sqlalchemy import JSON, DateTime, ForeignKey, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LaboratoryRole(str, Enum):
    TEACHER = "teacher"
    STUDENT = "student"


class Laboratory(Base):
    __tablename__ = "laboratory"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    balance_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class LaboratoryMember(Base):
    __tablename__ = "laboratory_member"

    laboratory_id: Mapped[int] = mapped_column(ForeignKey("laboratory.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(16))


class LaboratoryAccount(Base):
    __tablename__ = "laboratory_account"

    laboratory_id: Mapped[int] = mapped_column(ForeignKey("laboratory.id"), primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    credential_version: Mapped[str] = mapped_column(String(36))
    enabled: Mapped[bool] = mapped_column(default=True, server_default=true())


class TerminalSession(Base):
    """旧版会话记录，仅供清理实验室时删除残留数据。"""
    __tablename__ = "terminal_session"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    laboratory_id: Mapped[int] = mapped_column(ForeignKey("laboratory.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    binding_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
