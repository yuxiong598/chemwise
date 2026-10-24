"""仅本地采集端使用的设备接口，独立设备密钥不具备用户/库存权限。"""
import secrets
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.schemas.balance import AgentPoll
from app.services.remote_balance import remote_balance_service

router = APIRouter()
agent_bearer = HTTPBearer(auto_error=False)


def require_agent(credentials: HTTPAuthorizationCredentials | None = Depends(agent_bearer)):
    if settings.BALANCE_TRANSPORT != 'agent' or len(settings.BALANCE_AGENT_TOKEN) < 32:
        raise HTTPException(503, '云端天平采集接口尚未配置')
    if credentials is None or not secrets.compare_digest(credentials.credentials.encode('utf-8'), settings.BALANCE_AGENT_TOKEN.encode('utf-8')):
        raise HTTPException(401, '采集端身份验证失败')


@router.post('/poll', summary='本地采集端上报状态并获取称重指令', dependencies=[Depends(require_agent)])
def poll(body: AgentPoll):
    return remote_balance_service.poll(body)
