"""
试剂瓶相关的响应模型
"""
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.chemical_bottle import BottleStatus


class BottleUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    bottle_no: str | None = Field(default=None, min_length=1, max_length=50)
    tare_weight: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=4)
    initial_weight: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=4)
    current_weight: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=4)
    status: Literal[BottleStatus.IN_STOCK, BottleStatus.EMPTY, BottleStatus.SCRAPPED] | None = None
    remark: str | None = Field(default=None, max_length=255)

    @field_validator("bottle_no", "tare_weight", "initial_weight", "current_weight", "status")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("该字段不能为空")
        return value


class BottleOut(BaseModel):
    """试剂瓶信息（含所属化学品名称、当前净量）"""
    model_config = ConfigDict(from_attributes=True)

    id: int
    bottle_no: str
    chemical_id: int
    chemical_name: str | None
    cas_no: str | None
    # 重量统一返回 float：Pydantic v2 会把 Decimal 序列化成字符串，前端不便计算
    tare_weight: float
    initial_weight: float
    current_weight: float
    net_weight: float
    status: BottleStatus
    remark: str | None
    created_at: datetime
    updated_at: datetime
