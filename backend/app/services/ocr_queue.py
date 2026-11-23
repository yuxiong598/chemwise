"""单进程、固定工作线程的持久化 FIFO 队列；HTTP 请求不等待模型调用。"""
import logging
import re
import threading
from datetime import datetime, timedelta
from itertools import batched
from pathlib import Path

from sqlalchemy import select, update

from app.core.config import BASE_DIR, settings
from app.core.database import SessionLocal
from app.models.ocr_record import OcrRecord
from app.models.user import User, UserStatus
from app.services import label_provider

UPLOAD_DIR = BASE_DIR / "uploads" / "ocr"
PHOTO_NAME = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.(?:jpg|png|webp)")
IMAGE_MEDIA_TYPES = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
FINISHED_STATUSES = ("confirmed", "discarded")
EXPIRED_MESSAGE = "标签图片已过期，请重新拍照或使用人工输入"
logger = logging.getLogger(__name__)


class OcrQueue:
    def __init__(self, session_factory=SessionLocal, concurrency=None, provider=None, upload_dir=None):
        self.session_factory = session_factory
        self.concurrency = concurrency or settings.OCR_CONCURRENCY
        self.provider = provider or label_provider.recognize
        self.upload_dir = upload_dir or UPLOAD_DIR
        self.admission_lock = threading.Lock()
        self.claim_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.threads = []
        self.running = False

    def start(self):
        if any(thread.is_alive() for thread in self.threads):
            return
        self.stop_event.clear()
        # 上次进程中断时正在调用的任务，不自动重发以免不确定的重复计费。
        with self.session_factory() as db:
            db.execute(update(OcrRecord).where(OcrRecord.status == "processing").values(
                status="failed", error_msg="服务重启中断了识别，请重新识别或人工输入"))
            if not settings.DEEPSEEK_API_KEY.strip():
                db.execute(update(OcrRecord).where(OcrRecord.status == "queued").values(
                    status="failed", error_msg="识别服务未配置，请联系管理员或人工输入"))
            db.commit()
        self.running = bool(settings.DEEPSEEK_API_KEY.strip())
        self.threads = [threading.Thread(target=self._cleanup_worker, name="ocr-cleanup", daemon=True)]
        if self.running:
            self.threads.extend(threading.Thread(target=self._worker, name=f"ocr-{i}", daemon=True)
                                for i in range(self.concurrency))
        for thread in self.threads:
            thread.start()

    def stop(self):
        self.running = False
        self.stop_event.set()
        for thread in self.threads:
            thread.join(timeout=0.2)

    def photo_path(self, filename: str) -> Path | None:
        if PHOTO_NAME.fullmatch(filename):
            return self.upload_dir / filename
        return None

    def remove_photo(self, filename: str) -> None:
        path = self.photo_path(filename)
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.warning("暂时无法清理标签识别图片 %s，将在下次清理时重试", filename)

    def cleanup_photos(self) -> None:
        cutoff = datetime.now() - timedelta(hours=settings.OCR_IMAGE_RETENTION_HOURS)
        with self.session_factory() as db:
            db.execute(update(OcrRecord).where(
                OcrRecord.status.in_(("pending", "failed")),
                OcrRecord.created_at <= cutoff,
            ).values(status="discarded", error_msg=EXPIRED_MESSAGE))
            db.commit()

        if not self.upload_dir.is_dir():
            return
        cutoff_timestamp = cutoff.timestamp()
        photos = (path for path in self.upload_dir.iterdir() if PHOTO_NAME.fullmatch(path.name))
        for batch in batched(photos, 100):
            if self.stop_event.is_set():
                return
            # 与上传共用锁，避免将尚未提交的同名图片当作孤立文件删除。
            with self.admission_lock, self.session_factory() as db:
                statuses = dict(db.execute(select(OcrRecord.image_path, OcrRecord.status)
                    .where(OcrRecord.request_id.in_([path.stem for path in batch]))).all())
                for path in batch:
                    if statuses.get(path.name) in FINISHED_STATUSES:
                        self.remove_photo(path.name)
                    elif path.name not in statuses:
                        try:
                            if path.stat().st_mtime <= cutoff_timestamp:
                                self.remove_photo(path.name)
                        except FileNotFoundError:
                            continue

    def _cleanup_worker(self) -> None:
        while not self.stop_event.is_set():
            try:
                self.cleanup_photos()
            except Exception:
                logger.exception("标签识别图片清理失败，稍后重试")
            self.stop_event.wait(300)

    def _claim(self):
        # 锁只保护取任务的短事务，不覆盖图片读取或外部网络请求。
        with self.claim_lock, self.session_factory() as db:
            record = db.scalar(select(OcrRecord).where(OcrRecord.status == "queued")
                               .order_by(OcrRecord.id).limit(1).with_for_update(skip_locked=True))
            if record is None:
                return None
            user = db.get(User, record.operator_id)
            if not user or user.status != UserStatus.ENABLED:
                record.status, record.error_msg = "failed", "账号已被禁用，识别已停止"
                db.commit()
                return None
            if (datetime.now() - record.created_at).total_seconds() > settings.OCR_QUEUE_WAIT_SECONDS:
                record.status, record.error_msg = "failed", "排队等待超时，请重新识别或人工输入"
                db.commit()
                return None
            record.status, record.started_at = "processing", datetime.now()
            info = (record.id, record.image_path, record.model_name)
            db.commit()
            return info

    def _worker(self):
        while not self.stop_event.is_set():
            try:
                info = self._claim()
                if info is None:
                    self.stop_event.wait(0.25)
                    continue
                record_id, filename, model = info
                raw, parsed, error = None, None, None
                try:
                    path = self.upload_dir / filename
                    mime = IMAGE_MEDIA_TYPES[path.suffix]
                    content = self.provider(path.read_bytes(), mime, model, self.stop_event)
                    # 原始文本在解析前保存，格式错误也可追溯。
                    raw = {"content": content}
                    parsed = label_provider.parse_result(content)
                except ValueError as exc:
                    # 仅 provider 内部的固定提示可以对外，校验错误不回显原始内容。
                    error = str(exc) if type(exc) is ValueError and len(str(exc)) < 180 else "无法可靠读取名称，请人工纠错或重新拍照"
                except Exception:
                    error = "无法可靠读取名称，请人工纠错或重新拍照"
                with self.session_factory() as db:
                    record = db.scalar(select(OcrRecord).where(OcrRecord.id == record_id).with_for_update())
                    # 用户放弃或服务恢复已改变状态时，迟到的结果不得覆盖。
                    if record and record.status == "processing":
                        record.raw_result, record.parsed_result = raw, parsed
                        record.error_msg, record.status = error, "failed" if error else "pending"
                        db.commit()
            except Exception:
                logger.error("OCR 工作线程暂时无法访问任务存储")
                self.stop_event.wait(1)


ocr_queue = OcrQueue()
