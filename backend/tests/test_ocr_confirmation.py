"""CAS 为空时也必须核对完整名称，直接调用后端同样不能绕过。"""
import os
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import DefaultClause, MetaData, create_engine, text
from sqlalchemy.orm import Session

from app.core.database import Base
from app.api.v1.endpoints import ocr as ocr_routes
from app.models import Chemical, ChemicalCategory, HazardCategory, OcrRecord, User, UserRole
from app.schemas.ocr import LabelReview, OcrConfirm
from app.services import ocr_service
from app.services.ocr_queue import EXPIRED_MESSAGE, OcrQueue


class OcrConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite+pysqlite:///:memory:')
        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            cloned = table.to_metadata(metadata)
            for column in cloned.columns:
                if column.server_default is not None and 'ON UPDATE' in str(column.server_default.arg):
                    column.server_default = DefaultClause(text('CURRENT_TIMESTAMP'))
        metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.user = User(username='reviewer', password_hash='test', role=UserRole.ADMIN)
        category = ChemicalCategory(name='测试分类')
        self.db.add_all([self.user, category]); self.db.flush()
        self.chemical = Chemical(chinese_name='无水乙醇', english_name='Ethanol, absolute', cas_no='64-17-5', category_id=category.id)
        self.db.add(self.chemical); self.db.commit()
        photos = TemporaryDirectory()
        self.addCleanup(photos.cleanup)
        self.photo_dir = Path(photos.name)
        self.enterContext(patch.object(ocr_service.ocr_queue, 'upload_dir', self.photo_dir))

    def tearDown(self):
        self.db.close(); self.engine.dispose()

    def record(self, status='pending', *, created_at=None):
        request_id = str(uuid4())
        record = OcrRecord(request_id=request_id, operator_id=self.user.id, image_path=f'{request_id}.jpg',
                           image_hash='0' * 64, model_name='test', status=status, created_at=created_at)
        self.db.add(record); self.db.commit()
        (self.photo_dir / record.image_path).write_bytes(b'temporary label')
        return record

    def confirm(self, record, name, cas=None):
        return ocr_service.confirm(self.db, record.id,
            OcrConfirm(chemical_id=self.chemical.id, review=LabelReview(chinese_name=name, cas_no=cas,
                       cas_source='manual' if cas else 'none', cas_reviewed=bool(cas))), self.user)

    def test_blank_cas_rejects_wrong_or_partial_names_and_preserves_pending_record(self):
        for name in ['酚酞', '乙醇']:
            with self.subTest(name=name):
                record = self.record()
                with self.assertRaises(HTTPException) as caught:
                    self.confirm(record, name)
                self.assertEqual(caught.exception.status_code, 400)
                self.assertIn('名称与所选品种不一致', caught.exception.detail)
                self.db.refresh(record)
                self.assertEqual(record.status, 'pending')
                self.assertIsNone(record.chemical_id)
                self.assertIsNone(record.confirmed_result)

    def test_complete_chinese_and_english_names_work_without_cas(self):
        for name in ['无水乙醇', ' ETHANOL, ABSOLUTE ']:
            with self.subTest(name=name):
                result = self.confirm(self.record(), name)
                self.assertEqual(result.status, 'confirmed')
                self.assertEqual(result.chemical_id, self.chemical.id)

    def test_matching_cas_does_not_allow_a_different_name(self):
        with self.assertRaises(HTTPException) as caught:
            self.confirm(self.record(), '酚酞', '64-17-5')
        self.assertIn('名称与所选品种不一致', caught.exception.detail)

    def test_ocr_confirmation_appends_catalog_categories_using_reviewed_name(self):
        manual = HazardCategory(name='手工分类', sort=0)
        self.chemical.chinese_name = '高锰酸钾'
        self.chemical.cas_no = None
        self.chemical.hazard_categories.append(manual)
        job = self.record()
        job.parsed_result = {'chinese_name': '硝酸钾'}
        self.db.commit()
        result = self.confirm(job, '高锰酸钾')
        self.assertEqual(result.status, 'confirmed')
        expected = {'手工分类', '易制爆', '易制毒'}
        self.assertEqual({item['name'] for item in result.confirmed_result['chemical']['hazard_categories']}, expected)
        self.db.expire_all()
        self.assertEqual({item.name for item in self.chemical.hazard_categories}, expected)
        self.assertEqual(self.confirm(job, '高锰酸钾').status, 'confirmed')

    def test_confirm_and_discard_remove_photo_only_after_commit(self):
        job = self.record('failed')
        path = self.photo_dir / job.image_path
        self.assertEqual(ocr_routes.image(job.id, self.db, self.user).body, b'temporary label')
        with patch.object(self.db, 'commit', side_effect=RuntimeError('commit failed')):
            with self.assertRaises(RuntimeError):
                self.confirm(job, '无水乙醇')
        self.assertTrue(path.is_file())
        self.assertEqual(job.status, 'failed')
        result = self.confirm(job, '无水乙醇')
        self.assertFalse(path.exists())
        self.assertEqual(self.confirm(job, '无水乙醇').confirmed_result, result.confirmed_result)
        with self.assertRaises(HTTPException) as caught:
            ocr_routes.image(job.id, self.db, self.user)
        self.assertEqual(caught.exception.status_code, 404)

        job = self.record('processing')
        path = self.photo_dir / job.image_path
        ocr_service.discard(self.db, job.id, self.user)
        self.assertFalse(path.exists())
        self.assertEqual(ocr_service.discard(self.db, job.id, self.user).status, 'discarded')

    def test_cleanup_removes_finished_expired_and_old_orphan_photos(self):
        old = datetime.now() - timedelta(hours=ocr_service.settings.OCR_IMAGE_RETENTION_HOURS + 1)
        expired = self.record(created_at=old)
        old_failure = self.record('failed', created_at=old)
        confirmed = self.record('confirmed')
        discarded = self.record('discarded')
        actively_used = [self.record('queued', created_at=old), self.record('processing', created_at=old),
                         self.record('pending'), self.record('failed')]
        orphan = self.photo_dir / f'{uuid4()}.png'
        orphan.write_bytes(b'orphan')
        os.utime(orphan, (old.timestamp(), old.timestamp()))
        recent = self.photo_dir / f'{uuid4()}.webp'
        recent.write_bytes(b'recent')
        foreign = self.photo_dir / 'other.jpg'
        foreign.write_bytes(b'other')
        os.utime(foreign, (old.timestamp(), old.timestamp()))

        queue = OcrQueue(session_factory=lambda: Session(self.engine), upload_dir=self.photo_dir)
        queue.cleanup_photos()
        queue.cleanup_photos()
        self.db.expire_all()
        self.assertEqual(expired.error_msg, EXPIRED_MESSAGE)
        self.assertEqual(old_failure.status, 'discarded')
        self.assertEqual(confirmed.status, 'confirmed')
        for record in (expired, old_failure, confirmed, discarded):
            self.assertFalse((self.photo_dir / record.image_path).exists())
        self.assertFalse(orphan.exists())
        for path in [recent, foreign, *(self.photo_dir / record.image_path for record in actively_used)]:
            self.assertTrue(path.is_file())

        missing = actively_used[-1]
        (self.photo_dir / missing.image_path).unlink()
        with self.assertRaises(HTTPException) as caught:
            ocr_routes.image(missing.id, self.db, self.user)
        self.assertEqual(caught.exception.status_code, 404)
