"""隔离数据库的接口回归：不启动真实库的 lifespan，不修改本机业务数据。

运行：在 backend 下执行 python -m unittest discover -s tests -v
SQLite 用于流程/权限验证；MySQL 行锁并发行为需另行验证。
"""
import json
from io import BytesIO
import socket
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from urllib.parse import urlencode

import uvicorn
from openpyxl import load_workbook
from sqlalchemy import MetaData, create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.models.user_face import UserFace
from app.main import app
from app.models.user import User, UserRole
from app.utils.init_db import create_init_admin


class UserManagementTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            clone = table.to_metadata(metadata)
            # 只调整测试库 DDL，实际 ORM 和 MySQL 表结构保持原样。
            for column in clone.columns:
                if column.server_default is not None and 'ON UPDATE' in str(column.server_default.arg):
                    column.server_default.arg = text('CURRENT_TIMESTAMP')
        metadata.create_all(cls.engine)
        with Session(cls.engine) as db:
            db.add(User(username='test_admin', real_name='测试管理员', role=UserRole.ADMIN,
                        password_hash=hash_password('admin-test')))
            db.commit()

        def override_db():
            with Session(cls.engine) as db:
                yield db
        app.dependency_overrides[get_db] = override_db
        cls.sock = socket.socket()
        cls.sock.bind(('127.0.0.1', 0))
        cls.base = f'http://127.0.0.1:{cls.sock.getsockname()[1]}/api/v1'
        cls.server = uvicorn.Server(uvicorn.Config(app, lifespan='off', log_level='error'))
        cls.thread = threading.Thread(target=cls.server.run, kwargs={'sockets': [cls.sock]}, daemon=True)
        cls.thread.start()
        for _ in range(100):
            if cls.server.started:
                break
            time.sleep(0.05)
        if not cls.server.started:
            raise RuntimeError('测试 HTTP 服务未启动')
        cls.opener = build_opener(ProxyHandler({}))

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(timeout=10)
        app.dependency_overrides.pop(get_db, None)
        cls.sock.close()
        cls.engine.dispose()

    def call(self, method, path, body=None, token=None, expected=200, excel=False):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = f'Bearer {token}'
        request = Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                          headers=headers, method=method)
        try:
            response = self.opener.open(request, timeout=10)
        except HTTPError as error:
            response = error
        content = response.read()
        if excel and response.code == 200:
            self.assertEqual(response.headers.get_content_type(), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            self.assertIn('attachment;', response.headers['Content-Disposition'])
            workbook = load_workbook(BytesIO(content), read_only=True)
            self.addCleanup(workbook.close)
            return workbook.active
        data = json.loads(content)
        self.assertEqual(response.code, expected, data)
        return data

    def test_management_and_student_workflow(self):
        admin = self.call('POST', '/auth/login', {'username': 'test_admin', 'password': 'admin-test'})
        token = admin['access_token']
        admin_id = admin['user']['id']
        # 管理员名称与初始配置不同，重启初始化也不能重建默认管理员。
        with patch('app.utils.init_db.SessionLocal', lambda: Session(self.engine)), patch('builtins.print'):
            create_init_admin()
        self.assertEqual(self.call('GET', '/users', token=token)['total'], 1)
        self.call('GET', '/users', expected=401)
        student_body = dict(username='student_a', real_name='学生甲', user_no='2026001', role='student', password='  pass123  ')
        student = self.call('POST', '/users', student_body, token, 201)
        sid = student['id']
        self.assertNotIn('password_hash', student)
        self.assertNotIn('password', student)
        self.call('POST', '/users', student_body, token, 400)
        self.call('POST', '/users', {**student_body, 'username': 'other'}, token, 400)
        for invalid in ({'password': 'short'}, {'password': '汉' * 25}, {'real_name': '   '},
                        {'role': 'invalid'}, {'username': '   '}, {'status': 0}):
            with self.subTest(invalid=invalid):
                self.call('POST', '/users', {**student_body, **invalid}, token, 422)
        login = self.call('POST', '/auth/login', {'username': 'student_a', 'password': '  pass123  '})
        student_token = login['access_token']
        self.call('GET', '/users/me', token=student_token)
        self.call('GET', '/users', token=student_token, expected=403)
        self.call('POST', '/users', student_body, student_token, 403)
        profile = {k: v for k, v in student_body.items() if k != 'password'}
        for path, payload in ((f'/users/{sid}', profile), (f'/users/{sid}/status', {'status': 0}),
                              (f'/users/{sid}/password', {'password': 'hijack123'})):
            self.call('PUT', path, payload, student_token, 403)
        page = self.call('GET', '/users?keyword=2026001&role=student&status=1&size=1', token=token)
        self.assertEqual(page['total'], 1)
        self.assertEqual(page['items'][0]['id'], sid)
        self.assertEqual(self.call('GET', '/users?keyword=%25', token=token)['total'], 0)
        self.call('GET', '/users?page=0', token=token, expected=422)
        self.call('PUT', f'/users/{admin_id}/status', {'status': 0}, token, 400)
        self.call('PUT', f'/users/{admin_id}', dict(username='test_admin', real_name='管理员', role='student'), token, 400)
        self.call('PUT', '/users/999999/status', {'status': 0}, token, 404)
        self.call('PUT', f'/users/{sid}', {**profile, 'username': 'test_admin'}, token, 400)
        self.call('PUT', f'/users/{sid}', {**profile, 'real_name': '学生乙', 'user_no': ''}, token)
        # 同一账号可切换教师/管理员角色，也可由其他管理员降级或禁用。
        second = self.call('POST', '/users', dict(username='second_admin', real_name='第二管理员', role='admin', password='pass123'), token, 201)
        self.call('PUT', f"/users/{second['id']}", dict(username='second_admin', real_name='教师', role='teacher'), token)
        teacher_token = self.call('POST', '/auth/login', {'username': 'second_admin', 'password': 'pass123'})['access_token']
        self.call('GET', '/users', token=teacher_token, expected=403)
        self.call('PUT', f'/users/{sid}/password', {'password': 'newpass123'}, token)
        self.call('POST', '/auth/login', {'username': 'student_a', 'password': '  pass123  '}, expected=401)
        self.call('POST', '/auth/login', {'username': 'student_a', 'password': 'newpass123'})
        self.call('PUT', f'/users/{sid}/status', {'status': 0}, token)
        self.call('GET', '/users/me', token=student_token, expected=403)
        self.call('POST', '/auth/login', {'username': 'student_a', 'password': 'newpass123'}, expected=403)
        self.assertEqual(self.call('GET', '/users?status=0', token=token)['total'], 1)
        self.call('PUT', f'/users/{sid}/status', {'status': 1}, token)
        student_token = self.call('POST', '/auth/login', {'username': 'student_a', 'password': 'newpass123'})['access_token']
        category = self.call('POST', '/categories', {'name': '测试分类', 'sort': 0}, token, 201)
        chemical = self.call('POST', '/chemicals', {'chinese_name': '测试试剂', 'category_id': category['id'], 'min_stock': 0, 'unit': 'g'}, token, 201)
        inbound = {'chemical_id': chemical['id'], 'bottle_no': 'test-bottle', 'gross_weight': 500, 'tare_weight': 100}
        self.call('POST', '/stock/in', inbound, student_token, 403)
        self.call('POST', '/stock/in', inbound, token, 403)  # 密码登录尚未验证人脸。
        # 本套测试专注业务流程；隔离库中模拟已验证的签名凭证，完整刷脸链路另有专测。
        with Session(self.engine) as db:
            for uid in (admin_id, sid):
                db.get(User, uid).face_registered = True
                db.add(UserFace(user_id=uid, embedding=[1.0] + [0.0] * 127, version=f'test-face-{uid}'))
            db.commit()
        token = create_access_token(admin_id, face_version=f'test-face-{admin_id}')
        student_token = create_access_token(sid, face_version=f'test-face-{sid}')
        self.call('POST', '/stock/in', inbound, token, 201)
        outbound = self.call('POST', '/stock/out', {'bottle_no': 'test-bottle', 'weight_before': 500, 'weight_after': 480, 'purpose': '权限回归'}, student_token, 201)
        self.assertEqual(outbound['record']['operator_id'], sid)
        self.assertEqual(outbound['chemical_stock'], 480)
        # 禁用不删除账号，也不破坏历史流水关联。
        self.call('PUT', f'/users/{sid}/status', {'status': 0}, token)
        records = self.call('GET', '/stock/records', token=token)
        self.assertEqual(records['total'], 2)
        self.assertTrue(any(r['operator_id'] == sid for r in records['items']))
        # 操作人筛选不依赖管理员用户列表，禁用账号的历史记录仍可检索。
        self.call('PUT', f'/users/{sid}', {**profile, 'real_name': '学生乙', 'user_no': '20261234'}, token)
        for term in ('学生', 'student_a', '20261234', '  学生乙  '):
            with self.subTest(operator=term):
                result = self.call('GET', '/stock/records?' + urlencode({'operator_keyword': term}), token=teacher_token)
                self.assertEqual(result['total'], 1)
                self.assertEqual(result['items'][0]['operator_id'], sid)
        for term in ('不存在的人', '%'):
            result = self.call('GET', '/stock/records?' + urlencode({'operator_keyword': term}), token=token)
            self.assertEqual(result['total'], 0)
        self.assertEqual(self.call('GET', '/stock/records?operator_keyword=%20%20', token=token)['total'], 2)
        criteria = {'operator_keyword': '学生乙', 'type': 'out', 'chemical_id': chemical['id'], 'keyword': 'test-bottle', 'size': 1}
        self.assertEqual(self.call('GET', '/stock/records?' + urlencode(criteria), token=token)['total'], 1)
        self.assertEqual(self.call('GET', '/stock/records?' + urlencode({**criteria, 'type': 'in'}), token=token)['total'], 0)
        self.call('GET', '/stock/records?' + urlencode({'operator_keyword': 'a' * 51}), token=token, expected=422)
        operator_export = self.call('GET', '/stock/records/export?' + urlencode({'operator_keyword': '学生乙'}), token=token, excel=True)
        self.assertEqual(operator_export.max_row, 4)
        self.assertEqual(operator_export.cell(4, 16).value, '学生乙')
        self.assertIn('操作人：学生乙', operator_export.cell(2, 1).value)
        self.call('GET', '/stock/records/export?' + urlencode({'operator_keyword': 'a' * 51}), token=token, expected=422)
        # Excel 按勾选 ID 查询，实际解包文件核对数量和字段，防止误导出全量。
        out_id = outbound['record']['id']
        selected = self.call('POST', '/stock/records/export', {'record_ids': [out_id]}, token, excel=True)
        self.assertEqual(selected.max_row, 4)
        self.assertEqual(selected.max_column, 18)
        self.assertEqual(selected.cell(4, 2).value, '出库')
        self.assertEqual(selected.cell(4, 11).value, 20)
        self.assertIn('所选日志', selected.cell(2, 1).value)
        ids = [r['id'] for r in records['items']]
        selected_both = self.call('POST', '/stock/records/export', {'record_ids': ids}, token, excel=True)
        self.assertEqual(selected_both.max_row, 5)
        duplicate = self.call('POST', '/stock/records/export', {'record_ids': [out_id, out_id]}, token, excel=True)
        self.assertEqual(duplicate.max_row, 4)
        for invalid_ids in ([], [0], [-1], ['invalid'], [out_id] * 1001):
            with self.subTest(record_ids=invalid_ids[:3]):
                self.call('POST', '/stock/records/export', {'record_ids': invalid_ids}, token, 422)
        self.call('POST', '/stock/records/export', {'record_ids': [out_id, 999999]}, token, 400)
        self.call('POST', '/stock/records/export', {'record_ids': [out_id]}, expected=401)
        self.call('POST', '/stock/records/export', {'record_ids': [out_id]}, student_token, 403)
        all_rows = self.call('GET', '/stock/records/export', token=token, excel=True)
        self.assertEqual(all_rows.max_row, 5)
        filtered = self.call('GET', '/stock/records/export?type=in', token=token, excel=True)
        self.assertEqual(filtered.max_row, 4)
        self.assertEqual(filtered.cell(4, 2).value, '入库')


if __name__ == '__main__':
    unittest.main()
