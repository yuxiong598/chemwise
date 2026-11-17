"""危险/管控分类字典及多选关联，独立于化学品种类分类。"""
from datetime import datetime
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Table, event, func
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base

chemical_hazard = Table(
    'chemical_hazard', Base.metadata,
    Column('chemical_id', ForeignKey('chemical.id'), primary_key=True),
    Column('hazard_id', ForeignKey('hazard_category.id'), primary_key=True, index=True),
)


class HazardCategory(Base):
    __tablename__ = 'hazard_category'
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    sort: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


@event.listens_for(HazardCategory.__table__, 'after_create')
def initial_hazard_categories(table, connection, **kwargs):
    # 仅首次建表初始化选项；不为任何化学品推断属性，也不恢复管理员已删除的选项。
    connection.execute(table.insert(), [dict(name=name, sort=index) for index, name in
                       enumerate(['易制毒', '易制爆', '易燃', '易爆', '有毒'])])
