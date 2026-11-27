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


def migrate_stock_laboratories(bind=engine):
    if bind.dialect.name != "mysql":
        return
    inspector = inspect(bind)
    with bind.begin() as connection:
        for table in ("chemical_bottle", "chemical_loan", "stock_record"):
            if any(column["name"] == "laboratory_id" for column in inspector.get_columns(table)):
                continue
            connection.execute(text(
                f"ALTER TABLE {table} ADD COLUMN laboratory_id INTEGER NULL, "
                f"ADD INDEX ix_{table}_laboratory_id (laboratory_id), "
                f"ADD CONSTRAINT fk_{table}_laboratory_id FOREIGN KEY (laboratory_id) REFERENCES laboratory (id)"
            ))


def migrate_stock_operation_requests(bind=engine):
    if bind.dialect.name != "mysql":
        return
    table = "stock_operation_verification"
    if any(column["name"] == "request_key" for column in inspect(bind).get_columns(table)):
        return
    with bind.begin() as connection:
        connection.execute(text(
            "ALTER TABLE stock_operation_verification ADD COLUMN request_key VARCHAR(64) NULL, "
            "ADD UNIQUE INDEX uq_stock_operation_request_key (request_key)"
        ))


def migrate():
    Base.metadata.create_all(bind=engine)
    migrate_bottle_status()
    migrate_stock_laboratories()
    migrate_stock_operation_requests()


if __name__ == '__main__':
    migrate()
