"""
化学品相关的请求/响应模型
"""
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.schemas.chemical_category import CategoryOut

HazardId = Annotated[int, Field(gt=0)]

# CAS 号格式：2~7 位数字-2 位数字-1 位校验位，如 64-17-5
CAS_PATTERN = r"^\d{2,7}-\d{2}-\d$"

# 可空的文本字段：前端表单留空时传 ""，统一转成 None
OPTIONAL_TEXT_FIELDS = ("english_name", "cas_no", "specification", "purity")


class ChemicalCreate(BaseModel):
    """新增化学品（不含库存：库存固定从 0 开始，只能通过出入库修改）"""
    # extra="forbid"：传入 stock 等未定义字段时直接报 422，避免误以为能改库存
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    chinese_name: str = Field(min_length=1, max_length=100, description="中文名")
    english_name: str | None = Field(default=None, max_length=200, description="英文名")
    cas_no: str | None = Field(default=None, max_length=30, pattern=CAS_PATTERN, description="CAS 号")
    category_id: int = Field(description="分类 ID")
    hazard_category_ids: list[HazardId] = Field(default_factory=list, max_length=100)
    specification: str | None = Field(default=None, max_length=50, description="规格")
    purity: str | None = Field(default=None, max_length=30, description="纯度")
    unit: str = Field(min_length=1, max_length=20, description="单位")
    min_stock: Decimal = Field(
        default=Decimal("0"), ge=0, max_digits=10, decimal_places=2, description="最低库存"
    )

    @field_validator(*OPTIONAL_TEXT_FIELDS, mode="before")
    @classmethod
    def empty_to_none(cls, v):
        if isinstance(v, str) and v.strip() == "":
            return None
        return v


class ChemicalUpdate(BaseModel):
    """修改化学品：只更新传入的字段，不允许修改库存"""
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    chinese_name: str | None = Field(default=None, min_length=1, max_length=100)
    english_name: str | None = Field(default=None, max_length=200)
    cas_no: str | None = Field(default=None, max_length=30, pattern=CAS_PATTERN)
    category_id: int | None = None
    hazard_category_ids: list[HazardId] | None = Field(default=None, max_length=100)
    specification: str | None = Field(default=None, max_length=50)
    purity: str | None = Field(default=None, max_length=30)
    unit: str | None = Field(default=None, min_length=1, max_length=20)
    min_stock: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)

    @field_validator(*OPTIONAL_TEXT_FIELDS, mode="before")
    @classmethod
    def empty_to_none(cls, v):
        if isinstance(v, str) and v.strip() == "":
            return None
        return v

    @field_validator("chinese_name", "category_id", "unit", "min_stock", "hazard_category_ids")
    @classmethod
    def not_null(cls, v):
        # 必填字段可以不传，但传了就不能是 null
        if v is None:
            raise ValueError("不能为空")
        return v


class ChemicalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    chinese_name: str
    english_name: str | None
    cas_no: str | None
    category_id: int
    category_name: str | None
    hazard_category_ids: list[int] = Field(default_factory=list)
    hazard_categories: list[CategoryOut] = Field(default_factory=list)
    specification: str | None
    purity: str | None
    unit: str
    # 返回用 float：Decimal 在 JSON 中会被序列化成字符串，前端不便计算
    stock: float
    min_stock: float
    is_low_stock: bool
    created_at: datetime
    updated_at: datetime


class ChemicalPage(BaseModel):
    """化学品分页结果"""
    items: list[ChemicalOut]
    total: int
    page: int
    size: int
