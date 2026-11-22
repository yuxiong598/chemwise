"""人脸录入、1:N 登录和当前账号 1:1 验证；凭证绑定本次人脸模板版本。"""
import threading
import time
from collections import deque
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, select

from app.core.config import settings
from app.core.security import create_access_token
from app.models.user import User, UserRole, UserStatus
from app.models.user_face import UserFace
from app.schemas.auth import LoginResponse, SessionResponse
from app.schemas.user import UserOut
from app.services.face_engine import face_engine, similarity

enrollment_lock = threading.Lock()


class FaceRateLimit:
    def __init__(self):
        self.lock = threading.Lock()
        self.hits = {}

    def check(self, key):
        now = time.monotonic()
        with self.lock:
            self.hits = {k: v for k, v in self.hits.items() if v and v[-1] > now - 60}
            if key not in self.hits and len(self.hits) >= 1024:
                raise HTTPException(429, '人脸服务繁忙，请稍后重试')
            hits = self.hits.setdefault(key, deque())
            while hits and hits[0] <= now - 60:
                hits.popleft()
            if len(hits) >= 30:
                raise HTTPException(429, '刷脸请求过于频繁，请一分钟后再试', headers={'Retry-After': '60'})
            hits.append(now)


face_rate_limit = FaceRateLimit()


def is_verified(db, user, claims):
    version = claims.get('face_version')
    if not version or not user.face_registered:
        return False
    return db.scalar(select(UserFace.id).where(UserFace.user_id == user.id,
                     UserFace.version == version, UserFace.model_name == 'sface_2021dec').limit(1)) is not None


def session_status(db, user, claims):
    return SessionResponse(user=UserOut.model_validate(user), face_verified=is_verified(db, user, claims),
                           login_method=claims.get('login_method', 'password'))


def _response(user, version, *, method, expires_at=None):
    token = create_access_token(user.id, face_version=version, login_method=method, expires_at=expires_at)
    return LoginResponse(access_token=token, user=UserOut.model_validate(user), face_verified=True, login_method=method)


def _samples(db, user_id):
    return list(db.scalars(select(UserFace).where(UserFace.user_id == user_id, UserFace.model_name == 'sface_2021dec')))


def verify_identity(db, user, encoded, claims):
    samples = _samples(db, user.id)
    if not user.face_registered or not samples:
        raise HTTPException(409, '当前账号尚未录入人脸，请联系管理员在用户管理中录入')
    feature = face_engine.feature(encoded)
    if max(similarity(feature, row.embedding) for row in samples) < settings.FACE_COSINE_THRESHOLD:
        raise HTTPException(403, '人脸与当前登录账号不一致，请本人重试或切换账号')
    # 首页核验只升级本次凭证，不延长原来的登录期限。
    return _response(user, samples[0].version, method=claims.get('login_method', 'password'), expires_at=claims['exp'])


def login_by_face(db, encoded):
    feature = face_engine.feature(encoded)
    rows = db.execute(select(UserFace, User).join(User, User.id == UserFace.user_id).where(
        User.status == UserStatus.ENABLED, User.face_registered.is_(True), UserFace.model_name == 'sface_2021dec')).all()
    scores, people, versions = {}, {}, {}
    for sample, user in rows:
        scores[user.id] = max(scores.get(user.id, -1), similarity(feature, sample.embedding))
        people[user.id], versions[user.id] = user, sample.version
    ranked = sorted(scores, key=scores.get, reverse=True)
    if not ranked or scores[ranked[0]] < settings.FACE_COSINE_THRESHOLD:
        raise HTTPException(403, '未能匹配已启用的账号，请重拍或使用账号密码登录')
    if len(ranked) > 1 and scores[ranked[0]] - scores[ranked[1]] < settings.FACE_LOGIN_MARGIN:
        raise HTTPException(403, '人脸匹配结果不明确，请使用账号密码登录，在办理业务时验证身份')
    best = ranked[0]
    return _response(people[best], versions[best], method='face')


def _lock_people(db, actor_id, user_id):
    # 与用户管理保持管理员优先的加锁顺序，等待后复核权限。
    list(db.scalars(select(User).where(User.role == UserRole.ADMIN).order_by(User.id).with_for_update()))
    actor = db.scalar(select(User).where(User.id == actor_id).with_for_update().execution_options(populate_existing=True))
    if actor is None or actor.role != UserRole.ADMIN or actor.status != UserStatus.ENABLED:
        raise HTTPException(403, '仅启用的管理员可管理人脸')
    user = db.scalar(select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True))
    if user is None:
        raise HTTPException(404, '用户不存在')
    return user


def enroll(db, user_id, images, actor):
    features = [face_engine.feature(image) for image in images]
    if any(similarity(features[i], features[j]) < settings.FACE_COSINE_THRESHOLD for i in range(3) for j in range(i)):
        raise HTTPException(400, '三张照片未能匹配同一人，请保持同一人并重新采集')
    if not enrollment_lock.acquire(blocking=False):
        raise HTTPException(429, '其他人脸资料正在保存，请稍后重试')
    actor_id = actor.id
    try:
        db.rollback()  # 推理结束后重新获取快照，避免漏看刚录入的重复人员。
        user = _lock_people(db, actor_id, user_id)
        if user.status != UserStatus.ENABLED:
            raise HTTPException(400, '请先启用账号，再录入人脸')
        others = db.scalars(select(UserFace).where(UserFace.user_id != user_id))
        if any(similarity(feature, row.embedding) >= settings.FACE_COSINE_THRESHOLD for row in others for feature in features):
            raise HTTPException(409, '该人脸已录入其他账号，请核对人员与账号')
        version = str(uuid4())
        db.execute(delete(UserFace).where(UserFace.user_id == user_id))
        db.add_all([UserFace(user_id=user_id, embedding=feature, version=version) for feature in features])
        user.face_registered = True
        db.commit()
        return {'registered': True, 'samples': 3}
    except Exception:
        db.rollback()
        raise
    finally:
        enrollment_lock.release()


def remove(db, user_id, actor):
    with enrollment_lock:
        actor_id = actor.id
        try:
            db.rollback()
            user = _lock_people(db, actor_id, user_id)
            db.execute(delete(UserFace).where(UserFace.user_id == user_id))
            user.face_registered = False
            db.commit()
            return {'removed': True}
        except Exception:
            db.rollback()
            raise
