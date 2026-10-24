"""隔离库 + 真实 HTTP 验证权限链；模拟特征，不采集真实用户生物信息。"""
import base64
import json
import socket
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn
from fastapi import HTTPException
from sqlalchemy import MetaData, create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token, decode_access_token, hash_password
from app.main import app
from app.models.user import User, UserRole
from app.models.user_face import UserFace
from app.services import face_service
from app.services.face_engine import decode_photo, normalize, similarity

A, B, C, UNKNOWN, AMBIGUOUS = [letter * 32 for letter in 'ABCDX']


def feature(image):
    result = [0.0] * 128
    if image == AMBIGUOUS:
        result[0] = result[1] = 1
    else:
        result[{A: 0, B: 1, C: 2, UNKNOWN: 3}[image]] = 1
    return normalize(result)


class FaceProtocolTest(unittest.TestCase):
    def test_image_limits_normalization_and_rate_limit(self):
        for image in ('!' * 32, base64.b64encode(b'not a jpeg' * 10).decode(),
                      base64.b64encode(b'\xff\xd8\xff' + bytes(100)).decode()):
            with self.assertRaises(HTTPException):
                decode_photo(image)
        with self.assertRaises(HTTPException):
            normalize([float('nan')] * 128)
        with self.assertRaises(HTTPException):
            normalize([0] * 128)
        self.assertAlmostEqual(similarity(feature(A), feature(A)), 1)
        self.assertEqual(similarity(feature(A), feature(B)), 0)
        limiter = face_service.FaceRateLimit()
        with patch('app.services.face_service.time.monotonic', return_value=100):
            for _ in range(30):
                limiter.check('one-client')
            with self.assertRaises(HTTPException) as error:
                limiter.check('one-client')
            self.assertEqual(error.exception.status_code, 429)
            limiter.check('another-client')
        with patch('app.services.face_service.time.monotonic', return_value=161):
            limiter.check('one-client')


class FaceWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            clone = table.to_metadata(metadata)
            for column in clone.columns:
                if column.server_default is not None and 'ON UPDATE' in str(column.server_default.arg):
                    column.server_default.arg = text('CURRENT_TIMESTAMP')
        metadata.create_all(self.engine)
        with Session(self.engine) as db:
            password = hash_password('pass123')
            db.add_all([User(username='face_admin', role=UserRole.ADMIN, real_name='管理员', password_hash=password),
                        User(username='face_student', role=UserRole.STUDENT, real_name='学生', password_hash=password),
                        User(username='face_other', role=UserRole.STUDENT, real_name='另一人', password_hash=password)])
            db.commit()
            self.users = {user.username: user.id for user in db.scalars(select(User))}
        def database():
            with Session(self.engine) as db:
                yield db
        app.dependency_overrides[get_db] = database
        self.patch_feature = patch.object(face_service.face_engine, 'feature', side_effect=feature)
        self.feature = self.patch_feature.start()
        self.patch_limit = patch.object(face_service, 'face_rate_limit', face_service.FaceRateLimit())
        self.patch_limit.start()
        self.sock = socket.socket(); self.sock.bind(('127.0.0.1', 0))
        self.base = f'http://127.0.0.1:{self.sock.getsockname()[1]}/api/v1'
        self.server = uvicorn.Server(uvicorn.Config(app, lifespan='off', log_level='error'))
        self.thread = threading.Thread(target=self.server.run, kwargs={'sockets': [self.sock]}, daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                break
            time.sleep(.02)
        self.assertTrue(self.server.started)
        self.opener = build_opener(ProxyHandler({}))
        self.admin = self.call('POST', '/auth/login', {'username': 'face_admin', 'password': 'pass123'})
        self.student = self.call('POST', '/auth/login', {'username': 'face_student', 'password': 'pass123'})

    def tearDown(self):
        self.server.should_exit = True; self.thread.join(timeout=5); self.sock.close()
        self.patch_feature.stop(); self.patch_limit.stop()
        app.dependency_overrides.pop(get_db, None)
        self.engine.dispose()

    def call(self, method, path, body=None, token=None, expected=200):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        request = Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers=headers)
        try:
            response = self.opener.open(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            data = json.loads(response.read())
            self.assertEqual(response.code, expected, data)
            if expected == 403 and path in ('/stock/in', '/stock/out') and '首页' in str(data):
                self.assertEqual(response.headers['X-Face-Verification'], 'required')
            return data

    def enroll(self, uid, photo, token=None, expected=200):
        return self.call('POST', f'/faces/users/{uid}', {'images': [photo] * 3}, token or self.admin['access_token'], expected)

    def test_password_home_verification_face_login_and_revocation(self):
        admin_id, student_id = self.users['face_admin'], self.users['face_student']
        admin, student = self.admin['access_token'], self.student['access_token']
        self.assertFalse(self.admin['face_verified'])
        self.call('GET', '/auth/session', expected=401)
        self.assertFalse(self.call('GET', '/auth/session', token=admin)['face_verified'])
        category = self.call('POST', '/categories', {'name': '人脸回归分类'}, admin, 201)
        chemical = self.call('POST', '/chemicals', {'chinese_name': '人脸测试试剂', 'category_id': category['id'], 'unit': 'g'}, admin, 201)
        inbound = {'chemical_id': chemical['id'], 'bottle_no': 'face-bottle', 'gross_weight': 500}
        self.call('POST', '/stock/in', inbound, admin, 403)
        self.enroll(admin_id, A, token=student, expected=403)
        self.enroll(admin_id, A)
        self.enroll(student_id, B)
        self.call('POST', '/auth/face-verify', {'image_base64': B}, admin, 403)
        self.call('POST', '/auth/face-verify', {'image_base64': A, 'user_id': student_id}, admin, 422)
        verified = self.call('POST', '/auth/face-verify', {'image_base64': A}, admin)
        self.assertTrue(verified['face_verified']); self.assertEqual(verified['login_method'], 'password')
        self.assertEqual(decode_access_token(admin)['exp'], decode_access_token(verified['access_token'])['exp'])
        admin_verified = verified['access_token']
        self.assertTrue(self.call('GET', '/auth/session', token=admin_verified)['face_verified'])
        self.call('POST', '/stock/in', inbound, admin_verified, 201)
        self.call('POST', '/stock/in', {**inbound, 'bottle_no': 'face-bottle-2'}, admin_verified, 201)
        outbound = {'bottle_no': 'face-bottle', 'weight_before': 500, 'weight_after': 490}
        self.call('POST', '/stock/out', outbound, student, 403)
        login = self.call('POST', '/auth/face-login', {'image_base64': B})
        self.assertEqual(login['user']['id'], student_id); self.assertTrue(login['face_verified']); self.assertEqual(login['login_method'], 'face')
        student_verified = login['access_token']
        self.call('POST', '/stock/in', {**inbound, 'bottle_no': 'student-no-admin'}, student_verified, 403)
        result = self.call('POST', '/stock/out', outbound, student_verified, 201)
        self.assertEqual(result['record']['operator_id'], student_id)
        self.call('POST', '/stock/out', {**outbound, 'weight_before': 490, 'weight_after': 480}, student_verified, 201)
        self.assertFalse(self.call('GET', '/auth/session', token=student)['face_verified'], '密码凭证不会自动被另一份刷脸凭证升级')
        self.call('POST', '/auth/face-login', {'image_base64': UNKNOWN}, expected=403)
        self.call('POST', '/auth/face-login', {'image_base64': AMBIGUOUS}, expected=403)
        self.enroll(self.users['face_other'], B, expected=409)
        # 管理员删除/重录后，之前签发的验证凭证不再允许出入库。
        self.call('DELETE', f'/faces/users/{student_id}', token=student_verified, expected=403)
        self.call('DELETE', f'/faces/users/{student_id}', token=admin)
        self.assertFalse(self.call('GET', '/auth/session', token=student_verified)['face_verified'])
        self.call('POST', '/stock/out', outbound, student_verified, 403)
        self.enroll(student_id, B)
        self.assertFalse(self.call('GET', '/auth/session', token=student_verified)['face_verified'])
        self.assertTrue(self.call('POST', '/auth/face-login', {'image_base64': B})['face_verified'])
        self.call('PUT', f'/users/{student_id}/status', {'status': 0}, admin)
        self.call('POST', '/auth/face-login', {'image_base64': B}, expected=403)
        self.call('GET', '/auth/session', token=student_verified, expected=403)
        expired = create_access_token(admin_id, face_version=decode_access_token(admin_verified)['face_version'], expires_at=1)
        self.call('GET', '/auth/session', token=expired, expected=401)
        self.call('GET', '/auth/session', token=admin_verified[:-8] + 'tampered', expected=401)

    def test_enrollment_consistency_missing_models_and_old_tokens(self):
        admin_id = self.users['face_admin']; admin = self.admin['access_token']
        self.call('POST', f'/faces/users/{admin_id}', {'images': [A, B, A]}, admin, 400)
        self.call('POST', f'/faces/users/{admin_id}', {'images': [A]}, admin, 422)
        self.call('POST', '/auth/face-verify', {'image_base64': A}, admin, 409)
        self.enroll(admin_id, A)
        old = create_access_token(admin_id)
        self.assertFalse(self.call('GET', '/auth/session', token=old)['face_verified'])
        with patch.object(face_service.face_engine, 'feature', side_effect=HTTPException(503, '模型尚未就绪')):
            self.call('POST', '/auth/face-login', {'image_base64': A}, expected=503)
            self.call('POST', '/auth/face-verify', {'image_base64': A}, admin, 503)
        self.assertFalse(self.call('POST', '/auth/login', {'username': 'face_admin', 'password': 'pass123', 'face_verified': True})['face_verified'])
        with Session(self.engine) as db:
            samples = list(db.scalars(select(UserFace).where(UserFace.user_id == admin_id)))
            self.assertEqual(len(samples), 3)
            self.assertEqual(len({sample.version for sample in samples}), 1)
            self.assertFalse(hasattr(samples[0], 'image_path'))
