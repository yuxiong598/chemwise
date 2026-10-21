"""
用户表的数据库读写操作（只做增删改查，不含业务判断）
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User, UserRole


def get_user_by_id(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def get_user_by_username(db: Session, username: str) -> User | None:
    return db.scalar(select(User).where(User.username == username))


def create_user(
    db: Session,
    *,
    username: str,
    password_hash: str,
    real_name: str = "",
    role: UserRole = UserRole.STUDENT,
    user_no: str | None = None,
) -> User:
    user = User(
        user_no=user_no,
        username=username,
        password_hash=password_hash,
        real_name=real_name,
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
