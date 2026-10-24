"""天平参数由管理员统一配置；登录用户称重时只连接已配置的设备。"""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from app.api.deps import get_current_user, require_admin
from app.models.user import User
from app.schemas.balance import BalanceConnect, BalanceSession, BalanceSettings
from app.services.balance_service import balance_service, list_ports
from app.services.balance_settings import balance_settings

router = APIRouter()


@router.get("/ports", summary="列出后端电脑的串口", dependencies=[Depends(get_current_user)])
def ports():
    return list_ports()


@router.get("/settings", summary="读取共用天平设置", response_model=BalanceSettings)
def settings(actor: User = Depends(get_current_user)):
    return balance_settings.get()


@router.put("/settings", summary="保存天平设置（管理员）", response_model=BalanceSettings)
def save_settings(body: BalanceSettings, actor: User = Depends(require_admin)):
    return balance_settings.save(body)


@router.post("/connect", summary="按系统设置连接天平，开始自动读取")
def connect(actor: User = Depends(get_current_user)):
    saved = balance_settings.get()
    if not saved.enabled:
        raise HTTPException(409, "系统未启用自动称重，请使用手工输入")
    config = BalanceConnect.model_validate(saved.model_dump(exclude={'enabled'}))
    return balance_service.connect(config, actor.id)


@router.get("/reading", summary="读取当前会话的最新重量（g）")
def reading(connection_id: UUID, actor: User = Depends(get_current_user)):
    return balance_service.read(connection_id, actor.id)


@router.post("/disconnect", summary="释放当前称重会话")
def disconnect(body: BalanceSession, actor: User = Depends(get_current_user)):
    balance_service.disconnect(body.connection_id, actor.id)
    return {"disconnected": True}
