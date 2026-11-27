"""
FastAPI 应用入口
启动命令（在 backend 目录下）：uvicorn app.main:app --reload
"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import get_db
from app.utils.init_db import init_db
from app.services.ocr_queue import ocr_queue
from app.services.balance_service import balance_service
from app.services.remote_balance import remote_balance_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    # FastAPI 的 lifespan 规定必须写成 async；这里只在启动时同步执行一次建表和初始化管理员
    init_db()
    ocr_queue.start()
    try:
        yield
    finally:
        balance_service.stop()
        remote_balance_service.stop()
        ocr_queue.stop()


app = FastAPI(
    title=settings.APP_NAME,
    debug=settings.DEBUG,
    lifespan=lifespan,
)

# 跨域配置：允许前端开发服务器访问
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Face-Verification", "X-Stock-Face-Verification"],
)

# 注册 v1 业务路由，统一前缀 /api/v1
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["健康检查"], summary="服务与数据库健康检查")
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception as e:
        db_status = f"error: {e}"
    return {"status": "ok", "database": db_status}


@app.get("/", include_in_schema=False)
def root():
    return {"message": f"{settings.APP_NAME} 后端运行中，接口文档见 /docs"}
