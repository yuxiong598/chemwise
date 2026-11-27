import asyncio
import json
import unittest
from unittest.mock import patch
from decimal import Decimal

from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
from sqlalchemy import DefaultClause, MetaData, create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.deps import authenticated_session, get_current_claims, get_current_user
from app.api.v1.endpoints.hazard_categories import router as hazard_router
from app.api.v1.endpoints.chemicals import router as chemical_router
from app.core.database import Base, get_db
from app.models import Chemical, ChemicalCategory, HazardCategory, User, UserRole
from app.schemas.chemical import ChemicalCreate, ChemicalUpdate, ChemicalOut
from app.schemas.chemical_category import CategoryCreate, CategoryUpdate, CategoryOrder
from app.schemas.stock import StockInRequest
from app.services import chemical_service, hazard_catalog, hazard_service, stock_service
from app.services.category_order import reorder_categories
from app.crud import chemical_category as kind_crud
from app.api.v1.endpoints.chemical_categories import router as kind_router


class HazardCategoryTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite+pysqlite:///:memory:', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            cloned = table.to_metadata(metadata)
            for column in cloned.columns:
                if column.server_default is not None and 'ON UPDATE' in str(column.server_default.arg):
                    column.server_default = DefaultClause(text('CURRENT_TIMESTAMP'))
        metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.kind = ChemicalCategory(name='溶剂')
        self.hazards = [HazardCategory(name=name, sort=index) for index, name in enumerate(['易燃', '有毒'])]
        self.users = [User(username=role.value, password_hash='test', role=role) for role in UserRole]
        self.db.add_all([self.kind, *self.hazards, *self.users]); self.db.commit()

    def tearDown(self):
        self.db.close(); self.engine.dispose()

    def create(self, name='试剂', ids=None):
        return chemical_service.create_chemical(self.db, ChemicalCreate(chinese_name=name, category_id=self.kind.id,
                                               unit='g', hazard_category_ids=ids or []))

    def test_multiselect_roundtrip_partial_update_and_clear(self):
        ids = [item.id for item in self.hazards]
        chemical = self.create(ids=ids + ids)
        response = ChemicalOut.model_validate(chemical)
        self.assertEqual(set(response.hazard_category_ids), set(ids))
        self.assertEqual([item.name for item in response.hazard_categories], ['易燃', '有毒'])
        chemical = chemical_service.update_chemical(self.db, chemical.id, ChemicalUpdate(english_name='Test reagent'))
        self.assertEqual(set(chemical.hazard_category_ids), set(ids))
        chemical = chemical_service.update_chemical(self.db, chemical.id, ChemicalUpdate(hazard_category_ids=[]))
        self.assertEqual(chemical.hazard_category_ids, [])
        with self.assertRaises(ValidationError): ChemicalUpdate(hazard_category_ids=None)
        with self.assertRaises(ValidationError): ChemicalUpdate(hazard_category_ids=[-1])

    def test_first_creation_seeds_options_but_restart_does_not_restore_deleted_ones(self):
        isolated = create_engine('sqlite+pysqlite:///:memory:')
        try:
            HazardCategory.__table__.create(isolated)
            with Session(isolated) as db:
                rows = hazard_service.list_categories(db)
                self.assertEqual([row.name for row in rows], ['易制毒', '易制爆', '易燃', '易爆', '有毒'])
                db.delete(rows[-1]); db.commit()
                HazardCategory.__table__.create(isolated, checkfirst=True)
                self.assertEqual(len(hazard_service.list_categories(db)), 4)
        finally:
            isolated.dispose()

    def test_filter_any_match_has_no_duplicates_and_supports_pagination(self):
        ids = [item.id for item in self.hazards]
        self.create('双标签试剂', ids); self.create('单标签试剂', ids[:1]); self.create('未标注试剂')
        query = dict(page=1, size=1, keyword=None, category_id=self.kind.id, low_stock=None, hazard_category_ids=ids)
        first = chemical_service.list_chemicals(self.db, **query)
        query['page'] = 2; second = chemical_service.list_chemicals(self.db, **query)
        self.assertEqual(first.total, 2); self.assertEqual(second.total, 2)
        self.assertNotEqual(first.items[0].id, second.items[0].id)

    def test_invalid_ids_are_rejected_and_used_categories_cannot_be_deleted(self):
        chemical = self.create(ids=[self.hazards[0].id])
        with self.assertRaises(HTTPException):
            chemical_service.update_chemical(self.db, chemical.id, ChemicalUpdate(hazard_category_ids=[999]))
        self.db.rollback()
        self.assertEqual(chemical.hazard_category_ids, [self.hazards[0].id])
        with self.assertRaises(HTTPException): hazard_service.delete_category(self.db, self.hazards[0].id)
        renamed = hazard_service.save_category(self.db, CategoryUpdate(name='易燃品'), self.hazards[0].id)
        self.assertEqual(ChemicalOut.model_validate(chemical).hazard_categories[0].name, renamed.name)
        with self.assertRaises(HTTPException): hazard_service.save_category(self.db, CategoryCreate(name='有毒'))

    def test_inbound_new_variety_keeps_hazards_in_same_transaction(self):
        ids = [item.id for item in self.hazards]
        new = ChemicalCreate(chinese_name='入库试剂', category_id=self.kind.id, unit='g', hazard_category_ids=ids)
        result = stock_service.stock_in(self.db, StockInRequest(new_chemical=new, bottle_no='HAZARD-01', gross_weight=Decimal('500')), self.users[0])
        chemical = chemical_service.get_chemical_or_404(self.db, result.record.chemical_id)
        self.assertEqual(set(chemical.hazard_category_ids), set(ids))

    def test_catalog_matches_names_only_across_all_three_source_documents(self):
        self.assertEqual(set(hazard_catalog.match_categories('高锰酸钾')), {'易制毒', '易制爆'})
        self.assertEqual(hazard_catalog.match_categories('过氧化氢溶液（３０％）'), ('易制爆',))
        self.assertEqual(hazard_catalog.match_categories('硫酸 98%'), ('易制毒',))
        self.assertEqual(hazard_catalog.match_categories('二硝酸镍'), ('易制爆',))
        self.assertEqual(hazard_catalog.match_categories(' Morphine '), ('麻醉药品',))
        self.assertEqual(hazard_catalog.match_categories('异戊巴比妥'), ('第二类精神药品',))
        self.assertEqual(hazard_catalog.match_categories('硫酸钠'), ())
        self.assertEqual(hazard_catalog.match_categories('64-17-5'), ())

    def test_inbound_saves_catalog_categories_with_a_new_variety_atomically(self):
        manual = self.hazards[1]
        new = ChemicalCreate(chinese_name='异戊巴比妥', category_id=self.kind.id, unit='g',
                             hazard_category_ids=[manual.id])
        request = StockInRequest(new_chemical=new, bottle_no='CATALOG-01', gross_weight=Decimal('500'))
        result = stock_service.stock_in(self.db, request, self.users[0])
        chemical = self.db.get(Chemical, result.record.chemical_id)
        self.assertEqual({item.name for item in chemical.hazard_categories}, {manual.name, '第二类精神药品'})

    def test_http_permissions_and_repeated_query_parameters(self):
        app = FastAPI()
        app.include_router(hazard_router, prefix='/hazard-categories')
        app.include_router(chemical_router, prefix='/chemicals')
        app.include_router(kind_router, prefix='/categories')
        app.dependency_overrides[get_db] = lambda: self.db
        chemical = self.create(ids=[item.id for item in self.hazards])
        chemical_id = chemical.id
        bottle = stock_service.stock_in(self.db, StockInRequest(
            chemical_id=chemical_id, bottle_no='TEST-BOTTLE', gross_weight=500,
        ), self.users[0]).bottle
        bottle_path = f'/chemicals/{chemical_id}/bottles/{bottle.id}'

        async def request(method, path, body=None, query=''):
            sent = []; consumed = False
            async def receive():
                nonlocal consumed
                if consumed: await asyncio.Event().wait()
                consumed = True
                return {'type': 'http.request', 'body': json.dumps(body).encode() if body else b'', 'more_body': False}
            async def send(message): sent.append(message)
            await asyncio.wait_for(app({'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'},
                'http_version': '1.1', 'method': method, 'scheme': 'http', 'path': path, 'raw_path': path.encode(),
                'query_string': query.encode(), 'headers': [(b'content-type', b'application/json')],
                'server': ('test', 80), 'client': ('test', 1)}, receive, send), timeout=10)
            status = next(item['status'] for item in sent if item['type'] == 'http.response.start')
            raw = b''.join(item.get('body', b'') for item in sent if item['type'] == 'http.response.body')
            return status, json.loads(raw) if raw else None

        for user in self.users:
            app.dependency_overrides[get_current_user] = lambda: user
            app.dependency_overrides[authenticated_session] = lambda: user.id
            status, rows = asyncio.run(request('GET', '/hazard-categories'))
            self.assertEqual(status, 200); self.assertEqual(len(rows), 2)
            if user.role != UserRole.ADMIN:
                for method, path, body in [('POST', '/hazard-categories', {'name': '非法新增'}),
                    ('PUT', f'/hazard-categories/{self.hazards[0].id}', {'name': '非法修改'}),
                    ('DELETE', f'/hazard-categories/{self.hazards[0].id}', None),
                    ('PUT', '/hazard-categories/order', {'ordered_ids': [item.id for item in self.hazards], 'previous_ids': [item.id for item in self.hazards]}),
                    ('PUT', '/categories/order', {'ordered_ids': [self.kind.id], 'previous_ids': [self.kind.id]}),
                    ('PUT', f'/chemicals/{chemical_id}', {'hazard_category_ids': []}),
                    ('PATCH', bottle_path, {'current_weight': 400}),
                    ('DELETE', bottle_path, None)]:
                    status, _ = asyncio.run(request(method, path, body)); self.assertEqual(status, 403)
        app.dependency_overrides[get_current_user] = lambda: self.users[0]
        app.dependency_overrides[get_current_claims] = lambda: {"sub": str(self.users[0].id)}
        ids_before = [item.id for item in self.hazards]
        status, ordered = asyncio.run(request('PUT', '/hazard-categories/order', {'ordered_ids': ids_before[::-1], 'previous_ids': ids_before}))
        self.assertEqual(status, 200); self.assertEqual([item['id'] for item in ordered], ids_before[::-1])
        status, ordered = asyncio.run(request('PUT', '/categories/order', {'ordered_ids': [self.kind.id], 'previous_ids': [self.kind.id]}))
        self.assertEqual(status, 200)
        status, created = asyncio.run(request('POST', '/hazard-categories', {'name': '易制爆'}))
        self.assertEqual(status, 201)
        status, _ = asyncio.run(request('DELETE', f"/hazard-categories/{created['id']}")); self.assertEqual(status, 204)
        ids = [item.id for item in self.hazards]
        status, data = asyncio.run(request('GET', '/chemicals', query='&'.join(f'hazard_category_ids={item}' for item in ids)))
        self.assertEqual(status, 200); self.assertEqual(data['total'], 1)
        self.assertEqual(set(data['items'][0]['hazard_category_ids']), set(ids))
        status, changed = asyncio.run(request('PATCH', bottle_path, {'current_weight': 400}))
        self.assertEqual(status, 200)
        self.assertEqual(changed['current_weight'], 400)
        status, _ = asyncio.run(request('DELETE', bottle_path))
        self.assertEqual(status, 204)
        status, bottles = asyncio.run(request('GET', f'/chemicals/{chemical_id}/bottles'))
        self.assertEqual(status, 200)
        self.assertEqual(bottles, [])
        app.dependency_overrides.pop(get_current_user)
        app.dependency_overrides.pop(authenticated_session)
        app.dependency_overrides.pop(get_current_claims)
        status, _ = asyncio.run(request('GET', '/hazard-categories')); self.assertEqual(status, 401)

    def test_reorder_both_dictionaries_persists_and_new_categories_append(self):
        chemical_service.create_category(self.db, CategoryCreate(name='无机酸'))
        for model, list_categories, create in [
            (ChemicalCategory, kind_crud.list_categories, lambda: chemical_service.create_category(self.db, CategoryCreate(name='新种类'))),
            (HazardCategory, hazard_service.list_categories, lambda: hazard_service.save_category(self.db, CategoryCreate(name='新危险分类'))),
        ]:
            with self.subTest(model=model.__name__):
                before = [row.id for row in list_categories(self.db)]
                reorder_categories(self.db, model, CategoryOrder(ordered_ids=before[::-1], previous_ids=before))
                self.db.expire_all()
                self.assertEqual([row.id for row in list_categories(self.db)], before[::-1])
                added = create()
                self.assertEqual([row.id for row in list_categories(self.db)], before[::-1] + [added.id])

    def test_reorder_rejects_stale_lists_and_rolls_back_failed_save(self):
        before = [row.id for row in hazard_service.list_categories(self.db)]
        body = CategoryOrder(ordered_ids=before[::-1], previous_ids=before)
        with patch.object(self.db, 'commit', side_effect=RuntimeError('save failed')):
            with self.assertRaises(RuntimeError): reorder_categories(self.db, HazardCategory, body)
        self.assertEqual([row.id for row in hazard_service.list_categories(self.db)], before)
        added = hazard_service.save_category(self.db, CategoryCreate(name='并发新增'))
        with self.assertRaises(HTTPException) as caught: reorder_categories(self.db, HazardCategory, body)
        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual([row.id for row in hazard_service.list_categories(self.db)], before + [added.id])
        with self.assertRaises(ValidationError): CategoryOrder(ordered_ids=[1, 1], previous_ids=[1, 2])
        with self.assertRaises(ValidationError): CategoryOrder(ordered_ids=[1, 3], previous_ids=[1, 2])
