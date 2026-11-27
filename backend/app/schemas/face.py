"""摄像头 JPEG 请求大小受限，不接收前端声明的“已验证”标志。"""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field


FaceImage = Annotated[str, Field(min_length=32, max_length=2800000)]


class FaceRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    image_base64: FaceImage


StockOperation = Literal["inbound", "borrow", "return", "outbound"]


class StockFaceRequest(FaceRequest):
    operation: StockOperation


class StockFaceResponse(BaseModel):
    verification: str
    operator_name: str | None = None


class FaceEnrollment(BaseModel):
    model_config = ConfigDict(extra='forbid')
    images: list[FaceImage] = Field(min_length=3, max_length=3)
