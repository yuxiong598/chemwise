"""仅保存 SFace 特征，不保存原始人脸照片；每次录入 3 个样本共用一个版本。"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class UserFace(Base):
    __tablename__ = 'user_face'

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('user.id'), index=True)
    embedding: Mapped[list] = mapped_column(JSON)
    version: Mapped[str] = mapped_column(String(36))
    model_name: Mapped[str] = mapped_column(String(50), default='sface_2021dec')
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
