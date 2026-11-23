"""
全局配置：从 backend/.env 读取环境变量
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal
from pydantic import Field

from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

# backend 目录的绝对路径，保证无论从哪里启动都能找到 .env
BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    # 应用
    APP_NAME: str = "化学品智能管理系统"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # 数据库
    DB_HOST: str = "127.0.0.1"
    DB_PORT: int = 3306
    DB_USER: str
    DB_PASSWORD: str
    DB_NAME: str = "chem_manage"

    # JWT
    JWT_SECRET_KEY: str = "please-change-me"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 120

    # 初始管理员：启动时若不存在则自动创建
    INIT_ADMIN_USERNAME: str = "admin"
    INIT_ADMIN_PASSWORD: str = "admin123"
    INIT_ADMIN_REAL_NAME: str = "系统管理员"

    # 跨域，逗号分隔的字符串
    CORS_ORIGINS: str = "http://localhost:5173"

    # 标签识别：密钥只保存在后端；本地排队限额按单进程计算。
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_MODEL: str = "deepseek-flash"
    OCR_CONCURRENCY: int = Field(default=5, ge=1, le=20)
    OCR_QUEUE_SIZE: int = Field(default=20, ge=1, le=100)
    OCR_TIMEOUT_SECONDS: int = Field(default=45, ge=5, le=120)
    OCR_QUEUE_WAIT_SECONDS: int = Field(default=180, ge=10, le=600)
    OCR_IMAGE_RETENTION_HOURS: int = Field(default=24, ge=1)

    # SFace 余弦相似度门槛，需按真实摄像头样本校准。
    FACE_COSINE_THRESHOLD: float = Field(default=0.5, ge=0.363, le=0.95)
    FACE_LOGIN_MARGIN: float = Field(default=0.08, ge=0.01, le=0.3)

    # 云端使用本地采集端主动上传，桌面开发仍直接读串口。
    BALANCE_TRANSPORT: Literal['local', 'agent'] = 'local'
    BALANCE_AGENT_TOKEN: str = ''

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def DATABASE_URL(self) -> URL:
        """拼接数据库连接地址；用 URL.create，密码含特殊字符也无需转义"""
        return URL.create(
            drivername="mysql+pymysql",
            username=self.DB_USER,
            password=self.DB_PASSWORD,
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME,
            query={"charset": "utf8mb4"},
        )

    @property
    def cors_origin_list(self) -> list[str]:
        """把逗号分隔的跨域地址转成列表"""
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """单例获取配置，避免重复读取 .env"""
    return Settings()


settings = get_settings()
