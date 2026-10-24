"""天平仅在登录用户主动连接后打开，不自动扫描或写入未知设备。"""
from uuid import UUID
from fastapi import APIRouter, Depends
from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.balance import BalanceConnect, BalanceSession
from app.services.balance_service import balance_service, list_ports

router = APIRouter()


@router.get("/ports", summary="列出后端电脑的串口", dependencies=[Depends(get_current_user)])
def ports():
    return list_ports()


@router.post("/connect", summary="连接天平，开始自动读取")
def connect(body: BalanceConnect, actor: User = Depends(get_current_user)):
    return balance_service.connect(body, actor.id)


@router.get("/reading", summary="读取当前会话的最新重量（g）")
def reading(connection_id: UUID, actor: User = Depends(get_current_user)):
    return balance_service.read(connection_id, actor.id)


@router.post("/disconnect", summary="释放当前称重会话")
def disconnect(body: BalanceSession, actor: User = Depends(get_current_user)):
    balance_service.disconnect(body.connection_id, actor.id)
    return {"disconnected": True}
