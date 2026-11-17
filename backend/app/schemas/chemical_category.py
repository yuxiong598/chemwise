"""
化学品分类相关的请求/响应模型
"""
from datetime import datetime

from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CategoryOrder(BaseModel):
    model_config = ConfigDict(extra='forbid')
    ordered_ids: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=5000)
    previous_ids: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=5000)

    @model_validator(mode='after')
    def same_unique_ids(self):
        if (len(set(self.ordered_ids)) != len(self.ordered_ids)
                or len(set(self.previous_ids)) != len(self.previous_ids)
                or set(self.ordered_ids) != set(self.previous_ids)):
            raise ValueError('排序必须包含相同且不重复的分类 ID')
        return self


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
