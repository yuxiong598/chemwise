from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_claims, get_current_user, require_admin
from app.core.database import get_db
from app.core.security import hash_password
from app.models.laboratory import Laboratory, LaboratoryAccount, LaboratoryMember, TerminalSession
from app.models.chemical_loan import ChemicalLoan
from app.models.user import User, UserRole
from app.schemas.laboratory import (
    LaboratoryAccountOut, LaboratoryAccountStatusUpdate, LaboratoryAccountUpdate, LaboratoryCreate, LaboratoryListItem,
    LaboratoryMemberCandidate, LaboratoryMemberConfirmation, LaboratoryMemberOut, LaboratoryMemberRole, LaboratoryOut,
)
from app.schemas.user import PasswordReset
from app.services import face_service
from app.services.laboratory_service import LaboratoryAccess, get_laboratory, lock_access, resolve_access

router = APIRouter()


def set_account_credentials(account: LaboratoryAccount, username: str, password_hash: str) -> None:
    account.username = username
    account.password_hash = password_hash
    account.credential_version = str(uuid4())


@router.get("", response_model=list[LaboratoryListItem], summary="实验室列表", dependencies=[Depends(require_admin)])
def list_laboratories(db: Session = Depends(get_db)):
    return db.execute(
        select(Laboratory.id, Laboratory.name, LaboratoryAccount.username.label("account_username"),
               LaboratoryAccount.enabled.label("account_enabled"))
        .outerjoin(LaboratoryAccount, LaboratoryAccount.laboratory_id == Laboratory.id)
        .order_by(Laboratory.name, Laboratory.id)
    ).mappings().all()


@router.post("", response_model=LaboratoryOut, status_code=201, summary="新增实验室", dependencies=[Depends(require_admin)])
def create_laboratory(body: LaboratoryCreate, db: Session = Depends(get_db)):
    laboratory = Laboratory(name=body.name)
    account = None
    if body.account is not None:
        account = LaboratoryAccount()
        set_account_credentials(account, body.account.username, hash_password(body.account.password))
    db.add(laboratory)
    try:
        if account is not None:
            db.flush()
            account.laboratory_id = laboratory.id
            db.add(account)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if db.scalar(select(Laboratory.id).where(Laboratory.name == body.name)) is not None:
            raise HTTPException(409, "同名实验室已存在") from exc
        if body.account is not None and db.scalar(
            select(LaboratoryAccount.laboratory_id).where(LaboratoryAccount.username == body.account.username)
        ) is not None:
            raise HTTPException(409, "此实验室登录账号已被使用") from exc
        raise
    return laboratory


@router.get("/{laboratory_id}/account", response_model=LaboratoryAccountOut | None,
            dependencies=[Depends(require_admin)])
def get_laboratory_account(laboratory_id: int = Path(ge=1), db: Session = Depends(get_db)):
    get_laboratory(db, laboratory_id)
    return db.get(LaboratoryAccount, laboratory_id)


@router.put("/{laboratory_id}/account", response_model=LaboratoryAccountOut, dependencies=[Depends(require_admin)])
def save_laboratory_account(body: LaboratoryAccountUpdate, laboratory_id: int = Path(ge=1),
                            db: Session = Depends(get_db)):
    password_hash = hash_password(body.password)
    get_laboratory(db, laboratory_id, for_update=True)
    account = db.get(LaboratoryAccount, laboratory_id, with_for_update=True)
    if account is None:
        account = LaboratoryAccount(laboratory_id=laboratory_id)
        db.add(account)
    set_account_credentials(account, body.username, password_hash)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "此实验室登录账号已被使用") from exc
    return account


def lock_configured_account(db: Session, laboratory_id: int) -> LaboratoryAccount:
    get_laboratory(db, laboratory_id, for_update=True)
    account = db.get(LaboratoryAccount, laboratory_id, with_for_update=True)
    if account is None:
        raise HTTPException(404, "请先设置实验室登录账号")
    return account


@router.patch("/{laboratory_id}/account/password", response_model=LaboratoryAccountOut,
              dependencies=[Depends(require_admin)])
def reset_account_password(body: PasswordReset, laboratory_id: int = Path(ge=1), db: Session = Depends(get_db)):
    password_hash = hash_password(body.password)
    account = lock_configured_account(db, laboratory_id)
    set_account_credentials(account, account.username, password_hash)
    db.commit()
    return account


@router.patch("/{laboratory_id}/account/status", response_model=LaboratoryAccountOut,
              dependencies=[Depends(require_admin)])
def set_account_status(body: LaboratoryAccountStatusUpdate, laboratory_id: int = Path(ge=1),
                       db: Session = Depends(get_db)):
    account = lock_configured_account(db, laboratory_id)
    if account.enabled != body.enabled:
        account.enabled = body.enabled
        account.credential_version = str(uuid4())
    db.commit()
    return account


def member_manager(
    laboratory_id: int = Path(ge=1), actor: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> LaboratoryAccess:
    access = resolve_access(db, actor, laboratory_id)
    if access.role == UserRole.STUDENT:
        raise HTTPException(403, "仅管理员和本实验室老师可以管理成员")
    return access


def verified_member_manager(
    access: LaboratoryAccess = Depends(member_manager),
    claims: dict = Depends(get_current_claims), db: Session = Depends(get_db),
) -> LaboratoryAccess:
    if access.role == UserRole.TEACHER and not face_service.is_verified(db, access.user, claims):
        raise HTTPException(403, "请先刷脸验证老师本人身份", headers={"X-Face-Verification": "required"})
    return access


def confirm_change(db: Session, request: Request, access: LaboratoryAccess, image: str | None) -> None:
    if access.role == UserRole.TEACHER:
        if image is None:
            raise HTTPException(403, "请由老师本人刷脸确认本次成员变更")
        face_service.face_rate_limit.check(request.client.host if request.client else "unknown")
        face_service.confirm_identity(db, access.user, image)
    if lock_access(db, access).role == UserRole.STUDENT:
        raise HTTPException(403, "仅管理员和本实验室老师可以管理成员")


@router.get("/{laboratory_id}/member-candidates", response_model=list[LaboratoryMemberCandidate],
            summary="按姓名搜索可加入的人员", dependencies=[Depends(verified_member_manager)])
def search_member_candidates(name: str = Query(min_length=1, max_length=50), db: Session = Depends(get_db)):
    name = name.strip()
    if not name:
        return []
    return db.execute(
        select(User.id.label("user_id"), User.username, User.real_name, User.user_no, User.role.label("account_role"))
        .where(User.role != UserRole.ADMIN, User.real_name.contains(name, autoescape=True))
        .order_by(User.real_name != name, User.real_name, User.username)
        .limit(20)
    ).mappings().all()


@router.delete("/{laboratory_id}", status_code=204, summary="删除实验室", dependencies=[Depends(require_admin)])
def delete_laboratory(laboratory_id: int = Path(ge=1), db: Session = Depends(get_db)):
    laboratory = get_laboratory(db, laboratory_id, for_update=True)
    try:
        db.execute(delete(LaboratoryMember).where(LaboratoryMember.laboratory_id == laboratory_id))
        db.execute(delete(TerminalSession).where(TerminalSession.laboratory_id == laboratory_id))
        db.execute(delete(LaboratoryAccount).where(LaboratoryAccount.laboratory_id == laboratory_id))
        db.delete(laboratory)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "该实验室仍有关联记录，无法删除") from exc


def pending_loan(laboratory_id: int, user_id):
    return select(ChemicalLoan.id).where(
        ChemicalLoan.laboratory_id == laboratory_id, ChemicalLoan.borrower_id == user_id,
        ChemicalLoan.active_bottle_id.is_not(None),
    )


@router.get("/{laboratory_id}/members", response_model=list[LaboratoryMemberOut], summary="实验室成员列表")
def list_members(
    laboratory_id: int = Path(ge=1), access: LaboratoryAccess = Depends(verified_member_manager),
    db: Session = Depends(get_db),
):
    stmt = (
        select(User.id.label("user_id"), User.username, User.real_name, User.user_no, User.face_registered,
               User.role.label("account_role"), LaboratoryMember.role,
               pending_loan(laboratory_id, User.id).exists().label("has_pending_loans"))
        .join(LaboratoryMember, LaboratoryMember.user_id == User.id)
        .where(LaboratoryMember.laboratory_id == laboratory_id)
        .order_by(User.id)
    )
    if access.role == UserRole.TEACHER:
        stmt = stmt.where(User.role != UserRole.ADMIN)
    return db.execute(stmt).mappings().all()


@router.put(
    "/{laboratory_id}/members/{user_id}", response_model=LaboratoryMemberOut, summary="设定实验室成员角色",
)
def set_member(
    body: LaboratoryMemberRole, request: Request, laboratory_id: int = Path(ge=1), user_id: int = Path(ge=1),
    access: LaboratoryAccess = Depends(member_manager), db: Session = Depends(get_db),
):
    confirm_change(db, request, access, body.image_base64)
    user = db.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(404, "该用户不存在，请重新选择成员")
    if user.role == UserRole.ADMIN:
        raise HTTPException(409, "全局管理员已拥有实验室管理权限")
    membership = db.get(LaboratoryMember, (laboratory_id, user_id))
    if membership is None:
        membership = LaboratoryMember(laboratory_id=laboratory_id, user_id=user_id)
        db.add(membership)
    membership.role = body.role.value
    has_pending_loans = db.scalar(pending_loan(laboratory_id, user_id).limit(1)) is not None
    db.commit()
    return LaboratoryMemberOut(
        user_id=user.id, username=user.username, real_name=user.real_name,
        user_no=user.user_no, account_role=user.role, face_registered=user.face_registered, role=body.role,
        has_pending_loans=has_pending_loans,
    )


@router.delete("/{laboratory_id}/members/{user_id}", status_code=204, summary="移出实验室成员")
def remove_member(
    request: Request, body: LaboratoryMemberConfirmation | None = None,
    laboratory_id: int = Path(ge=1), user_id: int = Path(ge=1),
    access: LaboratoryAccess = Depends(member_manager), db: Session = Depends(get_db),
):
    confirm_change(db, request, access, body.image_base64 if body else None)
    member = db.get(LaboratoryMember, (laboratory_id, user_id), with_for_update=True)
    if member is None:
        raise HTTPException(404, "该用户不是本实验室成员")
    if access.role == UserRole.TEACHER and db.get(User, user_id, with_for_update=True).role == UserRole.ADMIN:
        raise HTTPException(403, "管理员的成员关系由全局管理员处理")
    pending = db.scalar(pending_loan(laboratory_id, user_id).limit(1).with_for_update())
    if pending is not None:
        raise HTTPException(409, "该成员还有未归还的化学品，结清后才能移出")
    db.delete(member)
    db.commit()
