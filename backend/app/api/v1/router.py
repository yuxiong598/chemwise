"""
v1 路由总入口：业务路由在这里统一注册
"""
from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    bottles,
    chemical_categories,
    chemicals,
    stock,
    users,
    ocr,
    balance,
    faces,
    balance_agent,
    hazard_categories,
    laboratories,
)

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["认证"])
api_router.include_router(users.router, prefix="/users", tags=["用户"])
api_router.include_router(laboratories.router, prefix="/laboratories", tags=["实验室"])
api_router.include_router(chemical_categories.router, prefix="/categories", tags=["化学品分类"])
api_router.include_router(hazard_categories.router, prefix='/hazard-categories', tags=['危险/管控分类'])
api_router.include_router(chemicals.router, prefix="/chemicals", tags=["化学品"])
api_router.include_router(bottles.router, prefix="/bottles", tags=["试剂瓶"])
api_router.include_router(stock.router, prefix="/stock", tags=["出入库"])
api_router.include_router(ocr.router, prefix="/ocr", tags=["标签识别"])
api_router.include_router(balance.router, prefix="/balance", tags=["天平"])
api_router.include_router(faces.router, prefix='/faces', tags=['人脸'])
api_router.include_router(balance_agent.router, prefix='/balance-agent', tags=['天平采集端'])
