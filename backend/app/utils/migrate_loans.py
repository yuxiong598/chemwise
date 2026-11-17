"""幂等增加领用表和领用中状态，不改写历史库存或出入库流水。"""
from sqlalchemy import inspect, text

from app.core.database import Base, engine
from app import models  # noqa: F401


def migrate_bottle_status(bind=engine):
    if bind.dialect.name != 'mysql':
        return
    column = next(col for col in inspect(bind).get_columns('chemical_bottle') if col['name'] == 'status')
    if 'borrowed' in getattr(column['type'], 'enums', []):
        return
    with bind.begin() as connection:
        connection.execute(text(
            "ALTER TABLE chemical_bottle MODIFY COLUMN status "
            "ENUM('in_stock','borrowed','empty','scrapped') NOT NULL DEFAULT 'in_stock' "
            "COMMENT '在库/领用中/已用完/已报废'"
        ))


def migrate():
    Base.metadata.create_all(bind=engine)
    migrate_bottle_status()


if __name__ == '__main__':
    migrate()
