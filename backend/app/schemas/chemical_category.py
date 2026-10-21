"""
化学品分类相关的请求/响应模型
"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CategoryCreate(BaseModel):
    """新增分类"""
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=50, description="分类名")
    sort: int = Field(default=0, description="排序值，越小越靠前")


class CategoryUpdate(BaseModel):
    """修改分类：只更新传入的字段"""
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=50, description="分类名")
    sort: int | None = Field(default=None, description="排序值")

    @field_validator("name", "sort")
    @classmethod
    def not_null(cls, v):
        # 字段可以不传，但传了就不能是 null
        if v is None:
            raise ValueError("不能为空")
        return v


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    sort: int
    created_at: datetime
