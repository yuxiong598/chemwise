"""为已有试剂瓶表增加软删除标记，保留瓶号与历史记录的关联。"""
from sqlalchemy import inspect, text

from app.core.database import engine


def migrate_bottle_deletion(bind=engine) -> None:
    if any(column["name"] == "is_deleted" for column in inspect(bind).get_columns("chemical_bottle")):
        return
    with bind.begin() as connection:
        connection.execute(text(
            "ALTER TABLE chemical_bottle ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT FALSE"
        ))
