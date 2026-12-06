"""
化学品表的数据库读写操作（只做增删改查，不含业务判断）
除 count_by_category 外，查询都会自动排除已软删除的记录
"""
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.chemical import Chemical
from app.models.laboratory_stock import LaboratoryStock


def get_chemical(db: Session, chemical_id: int) -> Chemical | None:
    stmt = (
        select(Chemical)
        .options(selectinload(Chemical.category))
        .where(Chemical.id == chemical_id, Chemical.is_deleted.is_(False))
    )
    return db.scalar(stmt)


def get_chemical_for_update(db: Session, chemical_id: int) -> Chemical | None:
    """入库 / 出库前锁定化学品行，防止并发修改库存"""
    stmt = (
        select(Chemical)
        .where(Chemical.id == chemical_id, Chemical.is_deleted.is_(False))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return db.scalar(stmt)


def list_chemicals(
    db: Session,
    *,
    page: int,
    size: int,
    keyword: str | None = None,
    category_id: int | None = None,
    low_stock: bool | None = None,
    hazard_category_ids: list[int] | None = None,
    laboratory_id: int | None = None,
    inventory_only: bool = False,
):
    """分页查询，返回 (当前页数据, 总条数)"""
    conditions = [Chemical.is_deleted.is_(False)]
    if keyword:
        like = f"%{keyword}%"
        conditions.append(
            or_(
                Chemical.chinese_name.like(like),
                Chemical.english_name.like(like),
                Chemical.cas_no.like(like),
            )
        )
    if category_id is not None:
        conditions.append(Chemical.category_id == category_id)
    if hazard_category_ids:
        # 多选筛选按“任一命中”，使用 EXISTS，避免多标签导致分页结果重复。
        from app.models.hazard_category import HazardCategory
        conditions.append(Chemical.hazard_categories.any(HazardCategory.id.in_(hazard_category_ids)))
    base = select(Chemical)
    stock = Chemical.stock
    if laboratory_id is not None:
        base = base.join(LaboratoryStock, and_(
            LaboratoryStock.laboratory_id == laboratory_id, LaboratoryStock.chemical_id == Chemical.id,
        ), isouter=not inventory_only)
        stock = func.coalesce(LaboratoryStock.stock, 0)
        if inventory_only:
            conditions.append(LaboratoryStock.bottle_count > 0)
    if low_stock is True:
        conditions.append(stock < Chemical.min_stock)
    elif low_stock is False:
        conditions.append(stock >= Chemical.min_stock)

    base = base.where(*conditions)
    total = db.scalar(base.with_only_columns(func.count(), maintain_column_froms=True))
    stmt = (
        base.add_columns(stock.label("visible_stock"))
        .options(selectinload(Chemical.category))  # 一次性加载分类，避免逐行查询
        .order_by(Chemical.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return db.execute(stmt).all(), total


def exists_duplicate(
    db: Session,
    *,
    cas_no: str,
    specification: str | None,
    purity: str | None,
    exclude_id: int | None = None,
) -> bool:
    """未删除记录中是否已存在相同「CAS 号 + 规格 + 纯度」（值为 None 时按 IS NULL 比较）"""
    stmt = select(Chemical.id).where(
        Chemical.is_deleted.is_(False),
        Chemical.cas_no == cas_no,
        Chemical.specification == specification,
        Chemical.purity == purity,
    )
    if exclude_id is not None:
        stmt = stmt.where(Chemical.id != exclude_id)
    return db.scalar(stmt.limit(1)) is not None


def count_by_category(db: Session, category_id: int) -> int:
    """统计分类下的化学品数量（含已软删除的，因为它们仍通过外键引用该分类）"""
    stmt = select(func.count()).select_from(Chemical).where(Chemical.category_id == category_id)
    return db.scalar(stmt)


def create_chemical(db: Session, data: dict) -> Chemical:
    chemical = Chemical(**data)
    db.add(chemical)
    db.commit()
    return get_chemical(db, chemical.id)


def update_chemical(db: Session, chemical: Chemical, data: dict) -> Chemical:
    for field, value in data.items():
        setattr(chemical, field, value)
    db.commit()
    return get_chemical(db, chemical.id)


def soft_delete_chemical(db: Session, chemical: Chemical) -> None:
    chemical.is_deleted = True
    db.commit()
