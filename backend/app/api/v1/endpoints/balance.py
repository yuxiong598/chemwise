"""天平参数由管理员统一配置；登录用户称重时只连接已配置的设备。"""
from uuid import UUID
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session
from app.api.deps import authenticated_session, get_current_claims, get_current_user, require_admin, scoped_access
from app.core.database import get_db
from app.models.laboratory import Laboratory
from app.schemas.balance import BalanceConnect, BalanceSession, BalanceSettings
from app.core.config import settings as app_settings
from app.services.balance_service import balance_service as local_balance_service
from app.services.remote_balance import remote_balance_service
from app.services.balance_settings import balance_settings
from app.services.laboratory_service import get_laboratory

router = APIRouter()
balance_service = remote_balance_service if app_settings.BALANCE_TRANSPORT == 'agent' else local_balance_service


def list_ports():
    return balance_service.ports()


@router.get("/ports", summary="列出天平所在电脑的串口", dependencies=[Depends(get_current_user)])
def ports():
    return list_ports()


def settings_for(laboratory: Laboratory | None) -> BalanceSettings:
    if laboratory is None:
        return balance_settings.get()
    return BalanceSettings.model_validate(laboratory.balance_config or {})


def balance_laboratory(
    laboratory_id: int | None = Query(None, ge=1),
    selected_id: int | None = Header(None, alias="X-Laboratory-Id", ge=1),
    claims: dict = Depends(get_current_claims), db: Session = Depends(get_db),
) -> Laboratory | None:
    access = scoped_access(db, claims, laboratory_id or selected_id)
    return db.get(Laboratory, access.laboratory_id) if access.laboratory_id else None


@router.get("/settings", summary="读取当前实验室的天平设置", response_model=BalanceSettings)
def settings(laboratory: Laboratory | None = Depends(balance_laboratory)):
    return settings_for(laboratory)


@router.put("/settings", summary="按实验室保存天平设置（管理员）", response_model=BalanceSettings,
            dependencies=[Depends(require_admin)])
def save_settings(
    body: BalanceSettings, laboratory: Laboratory | None = Depends(balance_laboratory), db: Session = Depends(get_db),
):
    if laboratory is None:
        return balance_settings.save(body)
    laboratory = get_laboratory(db, laboratory.id, for_update=True)
    laboratory.balance_config = body.model_dump()
    db.commit()
    return body


@router.post("/connect", summary="按系统设置连接天平，开始自动读取")
def connect(laboratory: Laboratory | None = Depends(balance_laboratory), owner: int | str = Depends(authenticated_session)):
    saved = settings_for(laboratory)
    if not saved.enabled:
        raise HTTPException(409, "系统未启用自动称重，请使用手工输入")
    config = BalanceConnect.model_validate(saved.model_dump(exclude={'enabled'}))
    return balance_service.connect(config, owner)


@router.get("/reading", summary="读取当前会话的最新重量（g）")
def reading(connection_id: UUID, owner: int | str = Depends(authenticated_session)):
    return balance_service.read(connection_id, owner)


@router.post("/disconnect", summary="释放当前称重会话")
def disconnect(body: BalanceSession, owner: int | str = Depends(authenticated_session)):
    balance_service.disconnect(body.connection_id, owner)
    return {"disconnected": True}
