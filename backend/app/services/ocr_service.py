"""任务提交、访问隔离、取消以及原子化人工确认。"""
import base64
import binascii
import hashlib
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.models.chemical import Chemical
from app.models.ocr_record import OcrRecord, TerminalOcrScope
from app.models.user import UserRole
from app.schemas.chemical import ChemicalCreate, ChemicalOut
from app.schemas.ocr import OcrOut
from app.services import chemical_service, hazard_catalog
from app.services.ocr_queue import EXPIRED_MESSAGE, ocr_queue
from app.services.label_provider import valid_cas


def in_terminal_scope(statement, terminal_scope):
    if terminal_scope:
        return statement.join(TerminalOcrScope, TerminalOcrScope.record_id == OcrRecord.id).where(
            TerminalOcrScope.verification_id == terminal_scope
        )
    return statement


def get_record(db, record_id, actor, *, lock=False, terminal_scope=None):
    statement = in_terminal_scope(select(OcrRecord).where(OcrRecord.id == record_id), terminal_scope)
    if actor.role != UserRole.ADMIN:
        statement = statement.where(OcrRecord.operator_id == actor.id)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    record = db.scalar(statement)
    if record is None:
        raise HTTPException(404, "识别记录不存在")
    return record


def record_out(db, record):
    result = OcrOut.model_validate(record)
    if record.status == "queued":
        result.queue_position = db.scalar(select(func.count()).select_from(OcrRecord)
                                          .where(OcrRecord.status == "queued", OcrRecord.id <= record.id))
    return result


def _decode_image(encoded):
    try:
        content = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(400, "图片编码无效，请重新选择文件") from None
    if not 32 <= len(content) <= 4 * 1024 * 1024:
        raise HTTPException(400, "图片大小需在 32 字节到 4 MB 之间")
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        extension = ".png"
    elif content.startswith(b"\xff\xd8\xff"):
        extension = ".jpg"
    elif content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        extension = ".webp"
    else:
        raise HTTPException(400, "仅支持 JPEG、PNG、WebP 图片，请勿上传其他文件")
    return content, extension


def submit(db, body, actor, *, terminal_scope=None):
    if not settings.DEEPSEEK_API_KEY.strip():
        raise HTTPException(503, "标签识别尚未配置 API Key，请联系管理员或使用人工输入")
    if not ocr_queue.running:
        raise HTTPException(503, "标签识别服务尚未启动，请使用人工输入")
    content, extension = _decode_image(body.image_base64)
    actor_id = actor.id
    digest = hashlib.sha256(content).hexdigest()
    request_id = str(body.request_id)
    # 入队、容量判断和落盘在同一短临界区完成；不会等待模型响应。
    with ocr_queue.admission_lock:
        # 鉴权查询可能已开启可重复读快照；容量判断必须在锁内获取新快照。
        db.rollback()
        record = db.scalar(select(OcrRecord).where(OcrRecord.request_id == request_id))
        if record:
            scope = db.get(TerminalOcrScope, record.id)
            if (record.operator_id != actor_id or record.image_hash != digest
                    or (scope.verification_id if scope else None) != terminal_scope):
                raise HTTPException(409, "请求编号已使用，请重新选择图片")
            return record_out(db, record)
        active = db.scalar(select(func.count()).select_from(OcrRecord).where(
            OcrRecord.status.in_(["queued", "processing"])))
        queued = db.scalar(select(func.count()).select_from(OcrRecord).where(OcrRecord.status == "queued"))
        if active >= ocr_queue.concurrency + settings.OCR_QUEUE_SIZE or queued >= settings.OCR_QUEUE_SIZE:
            raise HTTPException(503, "识别队列已满，请稍后再试或使用人工输入", headers={"Retry-After": "5"})
        own_active = db.scalar(in_terminal_scope(select(OcrRecord.id).where(
            OcrRecord.operator_id == actor_id, OcrRecord.status.in_(["queued", "processing"])
        ).limit(1), terminal_scope))
        if own_active:
            raise HTTPException(409, "您已有正在排队或识别的任务，请等待结果或先放弃该任务")
        filename = request_id + extension
        ocr_queue.upload_dir.mkdir(parents=True, exist_ok=True)
        path = ocr_queue.upload_dir / filename
        try:
            path.write_bytes(content)
            record = OcrRecord(request_id=request_id, operator_id=actor_id, image_path=filename,
                               image_hash=digest, model_name=settings.DEEPSEEK_MODEL, status="queued")
            db.add(record)
            if terminal_scope:
                db.flush()
                db.add(TerminalOcrScope(record_id=record.id, verification_id=terminal_scope))
            db.commit()
            db.refresh(record)
        except Exception:
            db.rollback()
            # 提交异常可能已在数据库成功落库，保留图片以免破坏可恢复任务。
            raise
        return record_out(db, record)


def discard(db, record_id, actor, *, terminal_scope=None):
    try:
        record = get_record(db, record_id, actor, lock=True, terminal_scope=terminal_scope)
        if record.status == "confirmed":
            raise HTTPException(409, "已确认的识别记录不能放弃")
        record.status = "discarded"
        filename = record.image_path
        db.commit()
        ocr_queue.remove_photo(filename)
        return record_out(db, record)
    except Exception:
        db.rollback()
        raise


def confirm(db, record_id, body, actor, *, terminal_scope=None):
    try:
        record = get_record(db, record_id, actor, lock=True, terminal_scope=terminal_scope)
        request_data = body.model_dump(mode="json")
        if record.status == "confirmed":
            if (record.confirmed_result or {}).get("request") != request_data:
                raise HTTPException(409, "该记录已确认，不能再次修改；请重新发起识别")
            ocr_queue.remove_photo(record.image_path)
            return record_out(db, record)
        if record.status == "discarded" and record.error_msg == EXPIRED_MESSAGE:
            raise HTTPException(409, EXPIRED_MESSAGE)
        if record.status not in ("pending", "failed"):
            raise HTTPException(409, "请等待识别结束，或使用纯人工输入")
        review = body.review
        parsed = record.parsed_result or {}
        if review.cas_no:
            if not review.cas_reviewed or not valid_cas(review.cas_no):
                raise HTTPException(400, "请核对 CAS 号格式和校验位，并勾选人工确认")
            if review.cas_source == "none":
                raise HTTPException(400, "请标明 CAS 号来源")
            if review.cas_source == "model" and (review.chinese_name != parsed.get("chinese_name")
                                                  or review.cas_no != parsed.get("cas_suggestion")):
                raise HTTPException(400, "名称或 CAS 已修改，原模型建议失效，请按人工修正重新确认")
        if body.chemical_id is not None:
            if body.hazard_category_ids:
                raise HTTPException(400, '匹配已有品种不能修改危险/管控分类，请由管理员编辑化学品信息')
            if body.category_id is not None:
                raise HTTPException(400, "请选择已有品种或新建品种其中一种")
            chemical = chemical_service.get_chemical_or_404(db, body.chemical_id, for_update=True)
            # CAS 可选，但名称始终必须与所选品种的完整中文名或英文名一致。
            # 搜索命中或相同 CAS 都不能替代名称核对，避免选择无关试剂。
            name = review.chinese_name.strip().lower()
            names = {value.strip().lower() for value in (chemical.chinese_name, chemical.english_name) if value}
            if name not in names:
                raise HTTPException(400, "人工确认的名称与所选品种不一致，请核对完整中文名或英文名后重新选择")
            # 用户填写的规格/纯度不能与所选品种冲突，更不能默默覆盖主数据。
            for field, label in (("specification", "规格"), ("purity", "纯度"), ("cas_no", "CAS 号")):
                value = getattr(review, field)
                stored = getattr(chemical, field)
                if value and value != stored:
                    raise HTTPException(400, f"人工确认的{label}与所选品种不一致，请重新选择品种")
        else:
            if actor.role != UserRole.ADMIN:
                raise HTTPException(403, "仅管理员可以新建化学品，出库请选择已有品种")
            if body.category_id is None:
                raise HTTPException(400, "新建品种请选择分类")
            chemical_service.get_category_or_404(db, body.category_id)
            chemical_service._check_duplicate(db, review.cas_no, review.specification, review.purity)
            data = ChemicalCreate(chinese_name=review.chinese_name, cas_no=review.cas_no,
                                  specification=review.specification, purity=review.purity,
                                  category_id=body.category_id, hazard_category_ids=body.hazard_category_ids, min_stock=body.min_stock, unit="g")
            chemical = Chemical(**chemical_service.chemical_create_data(db, data))
            db.add(chemical)
        if not terminal_scope:
            hazard_catalog.add_catalog_categories(db, chemical)
        db.flush()
        record.chemical_id = chemical.id
        record.confirmed_result = {"request": request_data, "chemical": ChemicalOut.model_validate(chemical).model_dump(mode="json")}
        record.status, record.confirmed_at = "confirmed", datetime.now()
        filename = record.image_path
        db.commit()
        ocr_queue.remove_photo(filename)
        db.refresh(record)
        return record_out(db, record)
    except IntegrityError:
        db.rollback()
        raise HTTPException(400, "数据冲突，请刷新后重新确认") from None
    except Exception:
        db.rollback()
        raise
