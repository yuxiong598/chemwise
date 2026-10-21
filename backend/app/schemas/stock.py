"""
出入库相关的请求 / 响应模型
"""
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.stock_record import StockRecordType
from app.schemas.bottle import BottleOut


class StockInRequest(BaseModel):
    """入库请求：称毛重、扫瓶号，净量由后端计算"""
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    chemical_id: int = Field(gt=0, description="化学品 ID")
    bottle_no: str = Field(min_length=1, max_length=50, description="瓶身企业内码")
    gross_weight: Decimal = Field(
        gt=0, max_digits=10, decimal_places=4, description="本次称重毛重(g)"
    )
    tare_weight: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=10,
        decimal_places=4,
        description="皮重(g)；新瓶不传按 0，复用旧瓶不传沿用原皮重",
    )
    purpose: str | None = Field(default=None, max_length=255, description="备注")

    @field_validator("purpose", mode="before")
    @classmethod
    def empty_to_none(cls, v):
        if isinstance(v, str) and not v.strip():
            return None
        return v


class StockRecordOut(BaseModel):
    """出入库记录（含化学品、瓶、操作人名称，方便前端直接展示）"""
    id: int
    type: StockRecordType
    quantity: float
    weight_before: float | None
    weight_after: float | None
    before_stock: float
    after_stock: float
    purpose: str | None
    created_at: datetime

    chemical_id: int
    chemical_name: str
    cas_no: str | None
    bottle_id: int
    bottle_no: str
    operator_id: int
    operator_name: str


class StockInResponse(BaseModel):
    """入库结果：记录 + 瓶的最新状态 + 品种总库存"""
    record: StockRecordOut
    bottle: BottleOut
    chemical_stock: float


class StockRecordPage(BaseModel):
    """出入库记录分页结果"""
    items: list[StockRecordOut]
    total: int
    page: int
    size: int


class StockOutRequest(BaseModel):
    """出库请求：前后各称一次，用量由后端按差值计算"""
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    bottle_no: str = Field(min_length=1, max_length=50, description="瓶身企业内码")
    weight_before: Decimal = Field(
        gt=0, max_digits=10, decimal_places=4, description="出库前毛重(g)"
    )
    weight_after: Decimal = Field(
        ge=0, max_digits=10, decimal_places=4, description="出库后毛重(g)"
    )
    purpose: str | None = Field(default=None, max_length=255, description="用途")

    @field_validator("purpose", mode="before")
    @classmethod
    def empty_to_none(cls, v):
        if isinstance(v, str) and not v.strip():
            return None
        return v


class StockOutResponse(BaseModel):
    """出库结果：记录 + 瓶的最新状态 + 品种总库存 + 重量偏差提示"""
    record: StockRecordOut
    bottle: BottleOut
    chemical_stock: float
    # 出库前重量与瓶记录偏差超过容差时给出提示；不拦截，前端可让用户确认
    weight_warning: str | None = None
