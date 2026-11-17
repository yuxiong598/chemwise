"""两类分类共用的原子排序；sort 仅用于内部持久化，不需要人工填写。"""
from fastapi import HTTPException
from sqlalchemy import select


def append_position(db, model):
    rows = list(db.scalars(select(model).order_by(model.id).with_for_update()))
    return max((row.sort for row in rows), default=-1) + 1


def reorder_categories(db, model, body):
    try:
        rows = list(db.scalars(select(model).order_by(model.id).with_for_update()
                               .execution_options(populate_existing=True)))
        current_ids = [row.id for row in sorted(rows, key=lambda row: (row.sort, row.id))]
        if current_ids != body.previous_ids:
            raise HTTPException(409, '分类列表或顺序已发生变化，请刷新后重新拖拽')
        by_id = {row.id: row for row in rows}
        for index, category_id in enumerate(body.ordered_ids):
            by_id[category_id].sort = index
        db.commit()
        return [by_id[category_id] for category_id in body.ordered_ids]
    except Exception:
        db.rollback()
        raise
