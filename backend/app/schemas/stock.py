"""
出入库相关的请求 / 响应模型
"""
from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.stock_record import StockRecordType
from app.schemas.bottle import BottleOut
from app.schemas.chemical import ChemicalCreate


class StockRecordSelection(BaseModel):
    """按明确的日志 ID 导出，空列表不能退化为全量导出。"""
    model_config = ConfigDict(extra="forbid")
    record_ids: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=1000)


class StockInRequest(BaseModel):
    """入库请求：称带瓶毛重、扫瓶号；库存按带瓶质量记录"""
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    request_id: UUID | None = None
    chemical_id: int | None = Field(default=None, gt=0, description="化学品 ID")
    new_chemical: ChemicalCreate | None = None

    @model_validator(mode="after")
    def one_chemical(self):
        if (self.chemical_id is None) == (self.new_chemical is None):
            raise ValueError("请选择已有品种或新建品种其中一种")
        return self
    bottle_no: str = Field(min_length=1, max_length=50, description="瓶身企业内码")
    gross_weight: Decimal = Field(
        gt=0, max_digits=10, decimal_places=4, description="本次称重带瓶毛重(g)"
    )
    tare_weight: Decimal | None = Field(
        default=None,
        ge=0,
        max_digits=10,
        decimal_places=4,
        description="皮重(g)，选填；只用于参考净量和判断用完，不参与库存扣减",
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
    loss_weight: float
    residual_weight: float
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
    """出库请求：前后各称一次，用量由后端按带瓶差值计算"""
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    bottle_no: str = Field(min_length=1, max_length=50, description="瓶身企业内码")
    weight_before: Decimal = Field(
        gt=0, max_digits=10, decimal_places=4, description="出库前带瓶毛重(g)"
    )
    weight_after: Decimal = Field(
        ge=0, max_digits=10, decimal_places=4, description="出库后带瓶毛重(g)"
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


class StockCheckOut(BaseModel):
    """库存对账：缓存库存 vs 按瓶汇总（均为带瓶质量）"""
    chemical_id: int
    chinese_name: str
    stock_cached: float
    stock_bottles: float
    # 差异 = 按瓶汇总 - 缓存库存；正数表示缓存偏小
    diff: float


class StockRecalcOut(BaseModel):
    """单个品种重算库存的结果"""
    chemical_id: int
    chinese_name: str
    old_stock: float
    new_stock: float
    diff: float


class StockRecalcAllOut(BaseModel):
    """全量重算结果"""
    items: list[StockRecalcOut]
    changed: int
