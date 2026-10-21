"""
试剂瓶相关的响应模型
"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.chemical_bottle import BottleStatus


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
