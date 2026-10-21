"""
用户表 ORM 模型
"""
import enum
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, SmallInteger, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class UserRole(str, enum.Enum):
    """用户角色"""
    ADMIN = "admin"
    TEACHER = "teacher"
    STUDENT = "student"


class UserStatus(enum.IntEnum):
    """账号状态"""
    DISABLED = 0
    ENABLED = 1


class User(Base):
    __tablename__ = "user"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, comment="主键")
    user_no: Mapped[str | None] = mapped_column(
        String(30), unique=True, nullable=True, comment="学号/工号（admin 可为空）"
    )
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True, comment="登录用户名")
    password_hash: Mapped[str] = mapped_column(String(255), comment="bcrypt 密码哈希")
    real_name: Mapped[str] = mapped_column(String(50), default="", comment="真实姓名")
    role: Mapped[UserRole] = mapped_column(
        # values_callable：数据库里存 'admin' 这样的值，而不是枚举名 'ADMIN'
        Enum(UserRole, values_callable=lambda e: [m.value for m in e], name="user_role"),
        default=UserRole.STUDENT,
        comment="角色：admin/teacher/student",
    )
    status: Mapped[int] = mapped_column(
        SmallInteger, default=UserStatus.ENABLED, comment="状态：1 启用 0 禁用"
    )
    face_registered: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否已录入人脸")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        # 数据库层面自动更新；onupdate 让 ORM 更新时也写入当前时间，并在之后自动刷新该属性
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        onupdate=func.now(),
        comment="更新时间",
    )
