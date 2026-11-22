"""本地匹配用户提供的易制爆、易制毒和 2013 年版麻醉/精神药品名录。"""
import json
import re
import unicodedata
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.chemical import Chemical
from app.models.hazard_category import HazardCategory
from app.services.hazard_service import list_categories

CATALOG_FILE = Path(__file__).resolve().parents[1] / "data" / "hazard_catalog.json"
DASHES = str.maketrans({"‐": "-", "‑": "-", "–": "-", "−": "-"})
CONCENTRATION = re.compile(r"(?:\[[^\[\]]*%[^\[\]]*\]|\([^()]*%[^()]*\)|\d+(?:\.\d+)?%)$")


def _name_key(name: str) -> str:
    normalized = unicodedata.normalize("NFKC", name).translate(DASHES)
    return "".join(normalized.casefold().split())


def _load_catalog() -> dict[str, tuple[str, ...]]:
    by_name: dict[str, list[str]] = {}
    for category, names in json.loads(CATALOG_FILE.read_text(encoding="utf-8")).items():
        for key in {_name_key(name) for name in names}:
            by_name.setdefault(key, []).append(category)
    return {key: tuple(categories) for key, categories in by_name.items()}


CATALOG_BY_NAME = _load_catalog()


def match_categories(name: str) -> tuple[str, ...]:
    key = _name_key(name)
    return CATALOG_BY_NAME.get(key, ()) or CATALOG_BY_NAME.get(CONCENTRATION.sub("", key), ())


def add_catalog_categories(db: Session, chemical: Chemical) -> None:
    """向品种追加命中分类，由 OCR 确认或入库调用方提交事务。"""
    matched = {*match_categories(chemical.chinese_name), *match_categories(chemical.english_name or "")}
    missing = matched.difference(category.name for category in chemical.hazard_categories)
    if not missing:
        return

    categories = list_categories(db)
    by_name = {category.name: category for category in categories}
    next_sort = max((category.sort for category in categories), default=-1) + 1
    for name in sorted(missing):
        category = by_name.get(name)
        if category is None:
            category = HazardCategory(name=name, sort=next_sort)
            next_sort += 1
        chemical.hazard_categories.append(category)
