"""后端电脑共用一份天平参数；原子保存，无需新增业务数据库表。"""
import json
import threading
from pathlib import Path

from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.balance import BalanceSettings


class BalanceSettingsStore:
    def __init__(self, path=None):
        self.path = Path(path) if path else Path(__file__).resolve().parents[2] / 'data' / 'balance_settings.json'
        self.lock = threading.Lock()

    def get(self):
        with self.lock:
            try:
                return BalanceSettings.model_validate_json(self.path.read_text(encoding='utf-8'))
            except FileNotFoundError:
                return BalanceSettings()
            except (OSError, ValidationError, ValueError):
                raise HTTPException(503, '天平配置读取失败，请管理员在系统管理中重新保存设置') from None

    def save(self, settings: BalanceSettings):
        with self.lock:
            temporary = self.path.with_suffix('.json.tmp')
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temporary.write_text(json.dumps(settings.model_dump(), ensure_ascii=False, indent=2), encoding='utf-8')
                temporary.replace(self.path)
            except OSError:
                raise HTTPException(503, '天平配置保存失败，请检查后端数据目录的写入权限') from None
            finally:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
            return settings


balance_settings = BalanceSettingsStore()
