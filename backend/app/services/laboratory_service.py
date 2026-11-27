from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.laboratory import Laboratory, LaboratoryMember
from app.models.user import User, UserRole
from app.schemas.auth import LaboratoryContext, SessionLaboratory


def get_laboratory(db: Session, laboratory_id: int, *, for_update: bool = False) -> Laboratory:
    laboratory = db.get(Laboratory, laboratory_id, with_for_update=for_update)
    if laboratory is None:
        raise HTTPException(404, "实验室不存在")
    return laboratory


def role_in(db: Session, laboratory_id: int, user: User) -> UserRole | None:
    if user.role == UserRole.ADMIN:
        return UserRole.ADMIN
    membership = db.get(LaboratoryMember, (laboratory_id, user.id))
    return UserRole(membership.role) if membership else None


def context_for(db: Session, user: User) -> LaboratoryContext:
    if user.role == UserRole.ADMIN:
        return LaboratoryContext(laboratories=[
            SessionLaboratory(id=lab.id, name=lab.name, role=UserRole.ADMIN)
            for lab in db.scalars(select(Laboratory).order_by(Laboratory.name))
        ])
    rows = db.execute(
        select(Laboratory, LaboratoryMember.role)
        .join(LaboratoryMember, LaboratoryMember.laboratory_id == Laboratory.id)
        .where(LaboratoryMember.user_id == user.id)
        .order_by(Laboratory.name)
    )
    return LaboratoryContext(laboratories=[
        SessionLaboratory(id=lab.id, name=lab.name, role=role) for lab, role in rows
    ])


@dataclass(frozen=True)
class LaboratoryAccess:
    user: User | None
    laboratory_id: int | None
    role: UserRole
    terminal_session: str | None = None
    terminal_version: str | None = None


def resolve_access(db: Session, actor: User, laboratory_id: int | None) -> LaboratoryAccess:
    if laboratory_id is None:
        if db.scalar(select(Laboratory.id).limit(1)) is None:
            return LaboratoryAccess(actor, None, actor.role)
        available = context_for(db, actor).laboratories
        if not available:
            raise HTTPException(403, "账号尚未加入实验室")
        if len(available) != 1:
            raise HTTPException(422, "请先选择实验室")
        laboratory_id = available[0].id
    role = role_in(db, laboratory_id, actor)
    if role is None:
        raise HTTPException(403, "无权访问该实验室")
    get_laboratory(db, laboratory_id)
    return LaboratoryAccess(actor, laboratory_id, role)


def lock_access(db: Session, access: LaboratoryAccess) -> LaboratoryAccess:
    if access.laboratory_id is None:
        return access
    get_laboratory(db, access.laboratory_id, for_update=True)
    if access.role == UserRole.ADMIN:
        return access
    membership = db.get(LaboratoryMember, (access.laboratory_id, access.user.id), with_for_update=True)
    if membership is None:
        raise HTTPException(403, "无权访问该实验室")
    return LaboratoryAccess(access.user, access.laboratory_id, UserRole(membership.role))
