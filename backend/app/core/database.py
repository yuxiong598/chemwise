"""
数据库：同步 engine、SessionLocal、ORM 基类 Base、get_db 依赖
"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,   # 取连接前先 ping，避免 MySQL 断开空闲连接后报错
    pool_recycle=3600,    # 1 小时回收连接
    echo=False,           # 设为 True 可在控制台打印 SQL，调试用
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类"""
    pass


def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖：每个请求一个 Session，请求结束自动关闭"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
