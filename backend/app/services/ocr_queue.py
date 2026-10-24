"""单进程、固定工作线程的持久化 FIFO 队列；HTTP 请求不等待模型调用。"""
import logging
import threading
from datetime import datetime

from sqlalchemy import select, update

from app.core.config import BASE_DIR, settings
from app.core.database import SessionLocal
from app.models.ocr_record import OcrRecord
from app.models.user import User, UserStatus
from app.services import label_provider

UPLOAD_DIR = BASE_DIR / "uploads" / "ocr"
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
        if self.running:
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
        if not settings.DEEPSEEK_API_KEY.strip():
            return
        self.running = True
        self.threads = [threading.Thread(target=self._worker, name=f"ocr-{i}", daemon=True)
                        for i in range(self.concurrency)]
        for thread in self.threads:
            thread.start()

    def stop(self):
        self.running = False
        self.stop_event.set()
        for thread in self.threads:
            thread.join(timeout=0.2)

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
                    mime = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[path.suffix]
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
