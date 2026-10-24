"""真实 HTTP + 临时数据库 + 模拟模型，覆盖排队/隔离/确认；不调用收费接口。"""
import base64
import json
import socket
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

import uvicorn
from sqlalchemy import MetaData, create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.main import app
from app.models.chemical import Chemical
from app.models.chemical_category import ChemicalCategory
from app.models.ocr_record import OcrRecord
from app.models.user import User, UserRole
from app.services import label_provider
from app.services.ocr_queue import OcrQueue

PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aXioAAAAASUVORK5CYII='
MODEL_TEXT = json.dumps({'chinese_name': '无水乙醇', 'cas_suggestion': '64-17-5', 'specification': '模型瞎猜', 'purity': '模型瞎猜'})


class LabelProviderTest(unittest.TestCase):
    def test_field_whitelist_and_cas(self):
        parsed = label_provider.parse_result(MODEL_TEXT)
        self.assertEqual(parsed['cas_suggestion'], '64-17-5')
        self.assertNotIn('purity', parsed)
        self.assertNotIn('specification', parsed)
        parsed = label_provider.parse_result('{"chinese_name":"试剂", "cas_suggestion":"64-17-6"}')
        self.assertIsNone(parsed['cas_suggestion'])
        with self.assertRaises(ValueError):
            label_provider.parse_result('{"chinese_name":null}')

    def test_transient_retry_and_auth_failure(self):
        response = json.dumps({'choices': [{'finish_reason': 'stop', 'message': {'content': MODEL_TEXT}}]}).encode()
        stop = threading.Event()
        with patch.object(stop, 'wait'), patch('app.services.label_provider.urlopen', side_effect=[
            HTTPError('https://example.test', 429, 'busy', {}, BytesIO()), BytesIO(response)
        ]) as send:
            self.assertEqual(label_provider.recognize(b'image', 'image/png', 'test-model', stop), MODEL_TEXT)
            self.assertEqual(send.call_count, 2)
            request = send.call_args.args[0]
            payload = json.loads(request.data)
            self.assertEqual(payload['model'], 'test-model')
            self.assertEqual(payload['thinking']['type'], 'disabled')
            self.assertTrue(payload['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/png;base64,'))
        with patch('app.services.label_provider.urlopen', side_effect=HTTPError('https://example.test', 401, 'secret-upstream-text', {}, BytesIO())) as send:
            with self.assertRaisesRegex(ValueError, '密钥无效'):
                label_provider.recognize(b'image', 'image/png', 'test-model', stop)
            self.assertEqual(send.call_count, 1)


class OcrWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = create_engine('sqlite:///' + str(Path(self.temp.name) / 'test.db'),
                                    connect_args={'check_same_thread': False, 'timeout': 10})
        with self.engine.connect() as conn:
            conn.execute(text('PRAGMA journal_mode=WAL'))
        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            clone = table.to_metadata(metadata)
            for column in clone.columns:
                if column.server_default is not None and 'ON UPDATE' in str(column.server_default.arg):
                    column.server_default.arg = text('CURRENT_TIMESTAMP')
        metadata.create_all(self.engine)
        self.factory = sessionmaker(self.engine, expire_on_commit=False)
        with self.factory() as db:
            password_hash = hash_password('pass123')
            db.add_all([User(username='admin', real_name='管理员', role=UserRole.ADMIN, password_hash=password_hash)] +
                       [User(username=f'student{i}', real_name=f'学生{i}', role=UserRole.STUDENT, password_hash=password_hash) for i in range(1, 6)])
            category = ChemicalCategory(name='测试分类', sort=0)
            db.add(category); db.flush()
            chemical = Chemical(chinese_name='无水乙醇', cas_no='64-17-5', specification='500mL', purity='AR', category_id=category.id)
            db.add(chemical); db.commit()
            self.category_id, self.chemical_id = category.id, chemical.id
            self.tokens = [create_access_token(u.id) for u in db.scalars(select(User).order_by(User.id))]
        self.release = threading.Event()
        self.active_lock = threading.Lock()
        self.active = self.max_active = 0

        def provider(*_args):
            with self.active_lock:
                self.active += 1
                self.max_active = max(self.max_active, self.active)
            try:
                self.release.wait(20)
                return MODEL_TEXT
            finally:
                with self.active_lock:
                    self.active -= 1
        self.provider = provider
        self.queue = OcrQueue(self.factory, concurrency=2, provider=provider, upload_dir=Path(self.temp.name) / 'images')
        self.patches = [patch('app.services.ocr_service.ocr_queue', self.queue),
                        patch('app.api.v1.endpoints.ocr.ocr_queue', self.queue),
                        patch.object(settings, 'DEEPSEEK_API_KEY', 'test-key'), patch.object(settings, 'OCR_QUEUE_SIZE', 2)]
        for item in self.patches:
            item.start()

        def get_test_db():
            with self.factory() as db:
                yield db
        app.dependency_overrides[get_db] = get_test_db
        self.sock = socket.socket(); self.sock.bind(('127.0.0.1', 0))
        self.base = f'http://127.0.0.1:{self.sock.getsockname()[1]}/api/v1'
        self.server = uvicorn.Server(uvicorn.Config(app, lifespan='off', log_level='error'))
        self.thread = threading.Thread(target=self.server.run, kwargs={'sockets': [self.sock]}, daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                break
            time.sleep(.05)
        self.opener = build_opener(ProxyHandler({}))

    def tearDown(self):
        self.release.set()
        self.queue.stop()
        for thread in self.queue.threads:
            thread.join(timeout=5)
        self.server.should_exit = True; self.thread.join(timeout=5); self.sock.close()
        app.dependency_overrides.pop(get_db, None)
        for item in reversed(self.patches):
            item.stop()
        self.engine.dispose(); self.temp.cleanup()

    def call(self, method, path, body=None, user=0, expected=200, image=False):
        headers = {'Content-Type': 'application/json'}
        if user is not None:
            headers['Authorization'] = 'Bearer ' + self.tokens[user]
        request = Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                          method=method, headers=headers)
        try:
            response = self.opener.open(request, timeout=10)
        except HTTPError as exc:
            response = exc
        data = response.read()
        self.assertEqual(response.code, expected, data[:1000])
        return data if image else json.loads(data)

    def submit(self, user=0, expected=202, body=None):
        return self.call('POST', '/ocr', body or {'request_id': str(uuid4()), 'image_base64': PNG}, user, expected)

    def wait_status(self, record_id, status, user=0):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            record = self.call('GET', f'/ocr/{record_id}', user=user)
            if record['status'] == status:
                return record
            time.sleep(.05)
        self.fail(f'任务 {record_id} 未进入 {status}：{record}')

    def test_queue_ownership_confirmation_and_recovery(self):
        self.call('GET', '/ocr/config', user=None, expected=401)
        self.assertIsNone(self.call('GET', '/ocr/active'))
        with patch.object(settings, 'DEEPSEEK_API_KEY', ''):
            self.assertFalse(self.call('GET', '/ocr/config')['enabled'])
            self.submit(expected=503)
        self.submit(expected=503)  # 工作线程未启动
        self.queue.running = True  # 容量验证阶段暂不消费队列
        self.call('POST', '/ocr', {'request_id': str(uuid4()), 'image_base64': '!' * 32}, expected=400)
        self.call('POST', '/ocr', {'request_id': str(uuid4()), 'image_base64': base64.b64encode(b'not an image' * 4).decode()}, expected=400)
        self.call('POST', '/ocr', {'request_id': 'invalid', 'image_base64': PNG}, expected=422)
        payload = {'request_id': str(uuid4()), 'image_base64': PNG}
        expired = self.submit(body=payload)
        self.assertEqual(self.call('GET', '/ocr/active')['id'], expired['id'])
        self.assertIsNone(self.call('GET', '/ocr/active', user=1))
        self.assertEqual(expired['id'], self.submit(body=payload)['id'])
        self.submit(expected=409)
        second = self.submit(user=1)
        self.assertEqual(second['queue_position'], 2)
        self.submit(user=2, expected=503)
        self.call('GET', f"/ocr/{expired['id']}", user=1, expected=404)
        self.call('GET', f"/ocr/{expired['id']}/image", user=1, expected=404)
        self.assertEqual(self.call('GET', f"/ocr/{expired['id']}/image", image=True), base64.b64decode(PNG))
        self.call('POST', f"/ocr/{second['id']}/confirm", {'review': {'chinese_name': '名称'}, 'chemical_id': self.chemical_id}, user=1, expected=409)
        self.call('POST', f"/ocr/{second['id']}/discard", user=1)
        with self.factory() as db:
            db.get(OcrRecord, expired['id']).created_at = datetime.now() - timedelta(minutes=10)
            interrupted = OcrRecord(request_id=str(uuid4()), operator_id=1, image_path='unused.png', image_hash='x' * 64,
                                    model_name='test', status='processing')
            db.add(interrupted); db.commit(); interrupted_id = interrupted.id
        self.queue.running = False
        self.queue.start()
        self.wait_status(expired['id'], 'failed')
        self.wait_status(interrupted_id, 'failed')
        self.assertTrue(self.call('GET', '/ocr/config')['enabled'])
        first = self.submit()
        self.wait_status(first['id'], 'processing')
        processing = self.submit(user=1)
        self.wait_status(processing['id'], 'processing', user=1)
        queued1 = self.submit(user=2)
        queued2 = self.submit(user=3)
        self.submit(user=4, expected=503)
        self.call('GET', '/chemicals')  # 模型阻塞期间业务接口仍可响应
        self.call('POST', f"/ocr/{processing['id']}/discard", user=1)
        self.release.set()
        ready = self.wait_status(first['id'], 'pending')
        self.wait_status(queued1['id'], 'pending', user=2)
        self.wait_status(queued2['id'], 'pending', user=3)
        self.assertEqual(self.max_active, 2)
        self.wait_status(processing['id'], 'discarded', user=1)
        self.assertNotIn('specification', ready['parsed_result'])
        self.assertNotIn('raw_result', ready)
        self.assertNotIn('image_path', ready)
        review = {'chinese_name': '无水乙醇', 'cas_no': '64-17-5', 'cas_source': 'model', 'cas_reviewed': False}
        self.call('POST', f"/ocr/{first['id']}/confirm", {'review': review, 'chemical_id': self.chemical_id}, expected=400)
        review.update(cas_reviewed=True, chinese_name='纠正后的名称')
        self.call('POST', f"/ocr/{first['id']}/confirm", {'review': review, 'chemical_id': self.chemical_id}, expected=400)
        new_body = {'review': {'chinese_name': '人工纠正名称', 'specification': '人工规格', 'purity': '人工纯度'}, 'category_id': self.category_id}
        confirmed = self.call('POST', f"/ocr/{first['id']}/confirm", new_body)
        cid = confirmed['chemical_id']
        self.assertEqual(confirmed['confirmed_result']['chemical']['stock'], 0)
        self.assertEqual(cid, self.call('POST', f"/ocr/{first['id']}/confirm", new_body)['chemical_id'])
        self.call('POST', f"/ocr/{first['id']}/confirm", {**new_body, 'review': {'chinese_name': '其他名称'}}, expected=409)
        self.call('POST', f"/ocr/{first['id']}/discard", expected=409)
        self.call('POST', f"/ocr/{queued2['id']}/confirm", new_body, user=3, expected=403)
        existing = {'review': {'chinese_name': '无水乙醇', 'cas_no': '64-17-5', 'cas_source': 'model', 'cas_reviewed': True, 'specification': '100mL'}, 'chemical_id': self.chemical_id}
        self.call('POST', f"/ocr/{queued2['id']}/confirm", existing, user=3, expected=400)
        existing['review']['specification'] = '500mL'
        self.call('POST', f"/ocr/{queued2['id']}/confirm", existing, user=3)
        self.queue.provider = lambda *_: 'not json'
        failed = self.submit(user=1)
        self.wait_status(failed['id'], 'failed', user=1)
        manual = {'review': {'chinese_name': '人工纠正'}, 'chemical_id': self.chemical_id}
        self.call('POST', f"/ocr/{failed['id']}/confirm", manual, user=1)
        with self.factory() as db:
            self.assertEqual(db.get(OcrRecord, failed['id']).raw_result['content'], 'not json')
            self.assertEqual(db.get(Chemical, self.chemical_id).specification, '500mL')
            self.assertEqual(db.get(Chemical, cid).specification, '人工规格')
        # 用户禁用后不能再提交识别。
        with self.factory() as db:
            db.get(User, 6).status = 0; db.commit()
        self.submit(user=5, expected=403)


if __name__ == '__main__':
    unittest.main()
