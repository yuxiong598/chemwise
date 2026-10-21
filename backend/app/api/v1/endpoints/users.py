"""
用户接口
"""
from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.models.user import User
from app.schemas.user import UserOut

router = APIRouter()


@router.get("/me", response_model=UserOut, summary="获取当前登录用户信息")
def read_me(current_user: User = Depends(get_current_user)):
    return current_user
