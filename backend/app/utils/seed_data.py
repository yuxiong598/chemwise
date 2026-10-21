"""
种子数据：初始分类 + 演示化学品（只建品种，不建试剂瓶）
- 可重复执行：已存在的分类 / 化学品会跳过
- 执行（在 backend 目录下）：python -m app.utils.seed_data
"""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.chemical import Chemical
from app.models.chemical_category import ChemicalCategory

# 初始分类：名称、排序值
CATEGORIES: list[tuple[str, int]] = [
    ("无机酸", 10),
    ("无机碱", 20),
    ("有机溶剂", 30),
    ("盐类", 40),
    ("指示剂", 50),
]

# 演示化学品：中文名、英文名、CAS、分类、规格、纯度、最低库存(g)
# 库存统一按 g 计，所以 unit 固定为 g；规格里的 mL 只作为标签信息
CHEMICALS: list[dict] = [
    {
        "chinese_name": "盐酸",
        "english_name": "Hydrochloric acid",
        "cas_no": "7647-01-0",
        "category": "无机酸",
        "specification": "500mL",
        "purity": "AR",
        "min_stock": Decimal("100"),
    },
    {
        "chinese_name": "硫酸",
        "english_name": "Sulfuric acid",
        "cas_no": "7664-93-9",
        "category": "无机酸",
        "specification": "500mL",
        "purity": "AR",
        "min_stock": Decimal("100"),
    },
    {
        "chinese_name": "氢氧化钠",
        "english_name": "Sodium hydroxide",
        "cas_no": "1310-73-2",
        "category": "无机碱",
        "specification": "500g",
        "purity": "AR",
        "min_stock": Decimal("100"),
    },
    {
        "chinese_name": "无水乙醇",
        "english_name": "Ethanol",
        "cas_no": "64-17-5",
        "category": "有机溶剂",
        "specification": "500mL",
        "purity": "AR",
        "min_stock": Decimal("200"),
    },
    {
        "chinese_name": "氯化钠",
        "english_name": "Sodium chloride",
        "cas_no": "7647-14-5",
        "category": "盐类",
        "specification": "500g",
        "purity": "AR",
        "min_stock": Decimal("100"),
    },
    {
        "chinese_name": "酚酞",
        "english_name": "Phenolphthalein",
        "cas_no": "77-09-8",
        "category": "指示剂",
        "specification": "25g",
        "purity": "IND",
        "min_stock": Decimal("5"),
    },
]


def get_or_create_category(db: Session, name: str, sort: int) -> tuple[ChemicalCategory, bool]:
    """按名称查分类，不存在则创建；返回 (分类对象, 是否新建)"""
    category = db.scalar(select(ChemicalCategory).where(ChemicalCategory.name == name))
    if category is not None:
        return category, False
    category = ChemicalCategory(name=name, sort=sort)
    db.add(category)
    db.flush()  # 拿到自增 id，供化学品关联
    return category, True


def get_or_create_chemical(db: Session, data: dict, category: ChemicalCategory) -> tuple[Chemical, bool]:
    """未删除记录中按「CAS + 规格 + 纯度」查重，不存在则创建；返回 (化学品对象, 是否新建)"""
    chemical = db.scalar(
        select(Chemical).where(
            Chemical.is_deleted.is_(False),
            Chemical.cas_no == data["cas_no"],
            Chemical.specification == data["specification"],
            Chemical.purity == data["purity"],
        )
    )
    if chemical is not None:
        return chemical, False
    chemical = Chemical(
        chinese_name=data["chinese_name"],
        english_name=data["english_name"],
        cas_no=data["cas_no"],
        category_id=category.id,
        specification=data["specification"],
        purity=data["purity"],
        unit="g",
        stock=Decimal("0"),
        min_stock=data["min_stock"],
    )
    db.add(chemical)
    db.flush()
    return chemical, True


def seed_data() -> None:
    """写入初始分类与演示化学品；已存在的跳过"""
    db = SessionLocal()
    try:
        new_categories = 0
        category_map: dict[str, ChemicalCategory] = {}
        for name, sort in CATEGORIES:
            category, created = get_or_create_category(db, name, sort)
            category_map[name] = category
            new_categories += int(created)

        new_chemicals = 0
        skipped_chemicals = 0
        for data in CHEMICALS:
            _, created = get_or_create_chemical(db, data, category_map[data["category"]])
            if created:
                new_chemicals += 1
            else:
                skipped_chemicals += 1

        db.commit()
        print(f"[seed_data] 分类：新增 {new_categories} 个，跳过 {len(CATEGORIES) - new_categories} 个")
        print(f"[seed_data] 化学品：新增 {new_chemicals} 个，跳过 {skipped_chemicals} 个")
        print("[seed_data] 完成（不创建试剂瓶，库存均为 0）")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed_data()
