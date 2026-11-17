"""上传、名称识别结果与人工确认字段；规格/纯度不从模型接收。"""
from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.chemical import CAS_PATTERN, HazardId


class OcrSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    # 只接受本地文件的 base64，不从用户 URL 下载图片。
    image_base64: str = Field(min_length=16, max_length=5592408)


class LabelResult(BaseModel):
    # 丢弃额外输出，尤其不接收模型猜测的纯度和规格。
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")
    chinese_name: str = Field(min_length=1, max_length=100)
    cas_suggestion: str | None = Field(default=None, max_length=30)
    warning: str | None = Field(default=None, max_length=300)


class LabelReview(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    chinese_name: str = Field(min_length=1, max_length=100)
    cas_no: str | None = Field(default=None, max_length=30, pattern=CAS_PATTERN)
    specification: str | None = Field(default=None, max_length=50)
    purity: str | None = Field(default=None, max_length=30)
    cas_source: Literal["model", "manual", "none"] = "none"
    cas_reviewed: bool = False

    @field_validator("cas_no", "specification", "purity", mode="before")
    @classmethod
    def blank_to_none(cls, value):
        return None if isinstance(value, str) and not value.strip() else value


class OcrConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review: LabelReview
    # 已有品种显式选择 ID；新建品种时传 category_id。
    chemical_id: int | None = Field(default=None, gt=0)
    category_id: int | None = Field(default=None, gt=0)
    hazard_category_ids: list[HazardId] = Field(default_factory=list, max_length=100)
    min_stock: Decimal = Field(default=Decimal("0"), ge=0, max_digits=10, decimal_places=2)


class OcrOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str
    chemical_id: int | None
    parsed_result: dict | None
    confirmed_result: dict | None
    error_msg: str | None
    created_at: datetime
    queue_position: int | None = None
