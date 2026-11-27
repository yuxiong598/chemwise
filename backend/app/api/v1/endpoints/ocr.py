"""标签识别：短请求提交、任务轮询和人工确认，路由保持同步。"""
from dataclasses import dataclass
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import authenticated_session, get_current_claims, get_current_user, personal_user, scoped_access
from app.core.config import settings
from app.core.database import get_db
from app.models.user import User
from app.models.ocr_record import OcrRecord
from app.schemas.ocr import OcrSubmit, OcrConfirm, OcrOut
from app.services import chemical_service, hazard_catalog, ocr_service, stock_operation
from app.services.ocr_queue import FINISHED_STATUSES, IMAGE_MEDIA_TYPES, ocr_queue

router = APIRouter()


@dataclass(frozen=True)
class OcrAccess:
    user: User
    terminal_verification_id: str | None = None
    laboratory_id: int | None = None

    def result(self, db: Session, result: OcrOut) -> OcrOut:
        if self.terminal_verification_id and result.confirmed_result and result.chemical_id:
            chemical = chemical_service.get_chemical_in_scope(db, result.chemical_id, self.laboratory_id)
            result.confirmed_result = {**result.confirmed_result, "chemical": chemical.model_dump(mode="json")}
        return result


def ocr_access(
    verification: str | None = Header(None, alias="X-Stock-Face-Verification", max_length=64),
    laboratory_id: int | None = Header(None, alias="X-Laboratory-Id", ge=1),
    claims: dict = Depends(get_current_claims), db: Session = Depends(get_db),
) -> OcrAccess:
    if "laboratory_account" not in claims:
        return OcrAccess(personal_user(claims, db))
    access = scoped_access(db, claims, laboratory_id)
    student = stock_operation.terminal_student(db, access, None, verification)
    return OcrAccess(student.user, stock_operation.proof_id(access, verification), access.laboratory_id)


@router.get("/config", summary="标签识别是否可用", dependencies=[Depends(authenticated_session)])
def config():
    return {"enabled": bool(settings.DEEPSEEK_API_KEY.strip()) and ocr_queue.running,
            "max_image_bytes": 4 * 1024 * 1024}


@router.get("/catalog-match", summary="按名称匹配本地管控名录", dependencies=[Depends(authenticated_session)])
def catalog_match(name: str = Query(min_length=1, max_length=100)) -> tuple[str, ...]:
    return hazard_catalog.match_categories(name)


@router.post("", response_model=OcrOut, status_code=202, summary="上传图片并加入识别队列")
def submit(body: OcrSubmit, db: Session = Depends(get_db), access: OcrAccess = Depends(ocr_access)):
    result = ocr_service.submit(db, body, access.user, terminal_scope=access.terminal_verification_id)
    return access.result(db, result)


@router.get("/active", response_model=OcrOut | None, summary="恢复自己的最新未完成任务")
def active(db: Session = Depends(get_db), actor: User = Depends(get_current_user)):
    record = db.scalar(select(OcrRecord).where(OcrRecord.operator_id == actor.id,
                       OcrRecord.status.in_(["queued", "processing", "pending"]))
                       .order_by(OcrRecord.id.desc()).limit(1))
    return ocr_service.record_out(db, record) if record else None


@router.get("/by-request/{request_id}", response_model=OcrOut | None, summary="恢复本次上传，避免刷新后重复识别")
def by_request(request_id: UUID, db: Session = Depends(get_db), access: OcrAccess = Depends(ocr_access)):
    record = db.scalar(ocr_service.in_terminal_scope(select(OcrRecord).where(
        OcrRecord.operator_id == access.user.id, OcrRecord.request_id == str(request_id),
    ), access.terminal_verification_id))
    return access.result(db, ocr_service.record_out(db, record)) if record else None


@router.get("/{record_id}", response_model=OcrOut, summary="查询自己的识别进度与结果")
def read(record_id: int, db: Session = Depends(get_db), access: OcrAccess = Depends(ocr_access)):
    record = ocr_service.get_record(db, record_id, access.user, terminal_scope=access.terminal_verification_id)
    return access.result(db, ocr_service.record_out(db, record))


@router.get("/{record_id}/image", summary="查看原始标签（需登录且有记录权限）")
def image(record_id: int, db: Session = Depends(get_db), actor: User = Depends(get_current_user)):
    record = ocr_service.get_record(db, record_id, actor)
    path = ocr_queue.photo_path(record.image_path)
    if path is None or record.status in FINISHED_STATUSES:
        raise HTTPException(404, "标签图片已清理或不可用")
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        raise HTTPException(404, "标签图片已清理或不可用") from None
    return Response(content, media_type=IMAGE_MEDIA_TYPES[path.suffix], headers={"Cache-Control": "no-store"})


@router.post("/{record_id}/confirm", response_model=OcrOut, summary="人工核对并匹配或新建品种")
def confirm(record_id: int, body: OcrConfirm, db: Session = Depends(get_db), access: OcrAccess = Depends(ocr_access)):
    result = ocr_service.confirm(db, record_id, body, access.user, terminal_scope=access.terminal_verification_id)
    return access.result(db, result)


@router.post("/{record_id}/discard", response_model=OcrOut, summary="放弃识别并转人工输入")
def discard(record_id: int, db: Session = Depends(get_db), access: OcrAccess = Depends(ocr_access)):
    return ocr_service.discard(db, record_id, access.user, terminal_scope=access.terminal_verification_id)
