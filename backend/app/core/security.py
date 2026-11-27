"""
安全工具：密码哈希（passlib + bcrypt）与 JWT 生成/校验（PyJWT）
"""
from datetime import datetime, timedelta, timezone

import jwt
from passlib.context import CryptContext

from app.core.config import settings

# bcrypt 密码上下文
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(plain_password: str) -> str:
    """明文密码 -> bcrypt 哈希"""
    return pwd_context.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """校验明文密码与哈希是否匹配"""
    return pwd_context.verify(plain_password, password_hash)


def create_access_token(subject: str | int, expires_minutes: int | None = None, *,
                        face_version: str | None = None, login_method: str = 'password',
                        expires_at: int | None = None, laboratory_session: dict | None = None) -> str:
    """
    生成 access token
    :param subject: 一般为用户 id，写入 sub 字段（PyJWT 要求 sub 为字符串）
    """
    minutes = expires_minutes or settings.JWT_EXPIRE_MINUTES
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject),
        "iat": now,
        "exp": expires_at if expires_at is not None else now + timedelta(minutes=minutes),
        "login_method": login_method,
    }
    if face_version:
        payload['face_version'] = face_version
    if laboratory_session is not None:
        payload["laboratory_account"] = laboratory_session
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """
    解析并校验 token（签名 + 过期时间）
    失败时抛出 jwt.ExpiredSignatureError / jwt.InvalidTokenError，由调用方处理
    """
    return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM],
                      options={'require': ['sub', 'iat', 'exp']})
