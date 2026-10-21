"""
v1 路由总入口：业务路由在这里统一注册
"""
from fastapi import APIRouter

from app.api.v1.endpoints import auth, chemical_categories, chemicals, users

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["认证"])
api_router.include_router(users.router, prefix="/users", tags=["用户"])
api_router.include_router(chemical_categories.router, prefix="/categories", tags=["化学品分类"])
api_router.include_router(chemicals.router, prefix="/chemicals", tags=["化学品"])
