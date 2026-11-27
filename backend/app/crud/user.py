"""
用户表的数据库读写操作（只做增删改查，不含业务判断）
"""
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.laboratory import LaboratoryMember
from app.models.user import User, UserRole


def list_users(
    db: Session, *, page: int, size: int, keyword=None, role=None, status=None, laboratory_id: int | None = None,
):
    filters = []
    if keyword:
        # 搜索按字面匹配，避免用户输入 % 或 _ 时变成通配符。
        filters.append(or_(*(column.contains(keyword, autoescape=True) for column in
                           (User.username, User.real_name, User.user_no))))
    if role is not None:
        filters.append(User.role == role)
    if status is not None:
        filters.append(User.status == status)
    if laboratory_id is not None:
        filters.append(select(LaboratoryMember.user_id).where(
            LaboratoryMember.user_id == User.id, LaboratoryMember.laboratory_id == laboratory_id,
        ).exists())
    total = db.scalar(select(func.count()).select_from(User).where(*filters))
    items = list(db.scalars(select(User).where(*filters).order_by(User.id.desc())
                           .offset((page - 1) * size).limit(size)))
    return items, total


def lock_admins(db: Session):
    """修改账号时先锁定管理员，防止并发禁用/降级最后的管理员。"""
    return list(db.scalars(select(User).where(User.role == UserRole.ADMIN)
                          .order_by(User.id).with_for_update().execution_options(populate_existing=True)))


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
