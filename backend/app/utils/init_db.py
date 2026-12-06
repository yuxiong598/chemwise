"""
初始化数据库：建表 + 创建初始管理员
- 启动时由 main.py 自动调用
- 也可手动执行（在 backend 目录下）：python -m app.utils.init_db
"""
from sqlalchemy import inspect, select, text

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.crud import user as user_crud
from app.models import User, UserRole  # noqa: F401  导入模型，确保 create_all 能发现表
from app.services.laboratory_stock_service import initialize_laboratory_stocks


def migrate_laboratory_account_status(bind=engine) -> None:
    table = "laboratory_account"
    if any(column["name"] == "enabled" for column in inspect(bind).get_columns(table)):
        return
    with bind.begin() as connection:
        connection.execute(text("ALTER TABLE laboratory_account ADD COLUMN enabled BOOLEAN NOT NULL DEFAULT 1"))


def create_tables() -> None:
    """根据 ORM 模型建表（只建不存在的表，不会修改已有表结构）"""
    Base.metadata.create_all(bind=engine)
    from app.utils.migrate_bottle_deletion import migrate_bottle_deletion
    from app.utils.migrate_loans import migrate_bottle_status, migrate_stock_laboratories, migrate_stock_operation_requests
    migrate_bottle_status()
    migrate_bottle_deletion()
    migrate_stock_laboratories()
    migrate_stock_operation_requests()
    migrate_laboratory_account_status()
    initialize_laboratory_stocks(engine)


def create_init_admin() -> None:
    """首次创建管理员；已有管理员时跳过，避免改名后重新创建默认账号。"""
    db = SessionLocal()
    try:
        if db.scalar(select(User.id).where(User.role == UserRole.ADMIN).limit(1)) is not None:
            print("[init_db] 已存在管理员，跳过创建")
            return
        if user_crud.get_user_by_username(db, settings.INIT_ADMIN_USERNAME):
            print(f"[init_db] 管理员 {settings.INIT_ADMIN_USERNAME} 已存在，跳过创建")
            return
        user_crud.create_user(
            db,
            username=settings.INIT_ADMIN_USERNAME,
            password_hash=hash_password(settings.INIT_ADMIN_PASSWORD),
            real_name=settings.INIT_ADMIN_REAL_NAME,
            role=UserRole.ADMIN,
        )
        print(f"[init_db] 已创建管理员 {settings.INIT_ADMIN_USERNAME}")
    finally:
        db.close()


def init_db() -> None:
    create_tables()
    create_init_admin()


if __name__ == "__main__":
    init_db()
