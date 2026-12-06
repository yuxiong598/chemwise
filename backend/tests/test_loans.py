"""隔离的 SQLite 数据库验证真实事务，不连接开发/生产 MySQL。"""
import asyncio
import json
import unittest
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from sqlalchemy import DefaultClause, MetaData, create_engine, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models import Chemical, ChemicalBottle, ChemicalCategory, User, UserRole, BottleStatus, StockRecord, ChemicalLoan
from app.models.laboratory import Laboratory
from app.models.laboratory_stock import LaboratoryStock
from app.schemas.bottle import BottleUpdate
from app.schemas.chemical import ChemicalCreate
from app.schemas.loan import BorrowRequest, ReturnRequest
from app.schemas.stock import StockInRequest, StockOutRequest
from app.services import loan_service, stock_service, chemical_service, stock_operation
from app.services.laboratory_service import LaboratoryAccess
from app.services.laboratory_stock_service import initialize_laboratory_stocks
from app.api.deps import laboratory_read_access
from app.api.v1.endpoints.stock import router as stock_router
from app.core.database import get_db


class LoanTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite+pysqlite:///:memory:', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            cloned = table.to_metadata(metadata)
            for column in cloned.columns:
                if column.server_default is not None and 'ON UPDATE' in str(column.server_default.arg):
                    column.server_default = DefaultClause(text('CURRENT_TIMESTAMP'))
        metadata.create_all(self.engine)
        self.db = Session(self.engine, autoflush=False)
        category = ChemicalCategory(name='测试分类')
        self.users = [User(username=role.value, password_hash='test', real_name=role.value, role=role) for role in UserRole]
        self.db.add_all([category, *self.users]); self.db.flush()
        self.chemical = Chemical(chinese_name='测试化学品', cas_no='67-66-3', category_id=category.id, stock=Decimal('1200'), min_stock=0)
        self.db.add(self.chemical); self.db.flush()
        self.bottles = [ChemicalBottle(chemical_id=self.chemical.id, bottle_no=f'B{i}', tare_weight=Decimal('100'),
                                       initial_weight=Decimal('600'), current_weight=Decimal('600')) for i in range(2)]
        self.db.add_all(self.bottles); self.db.commit()

    def tearDown(self):
        self.db.close(); self.engine.dispose()

    def borrow(self, bottle='B0', user=None, weight='600', request=None):
        body = BorrowRequest(request_id=request or uuid4(), bottle_no=bottle, weight_before=Decimal(weight))
        return loan_service.borrow(self.db, body, user or self.users[0])

    def finish(self, loan, weight='580', user=None, empty=False):
        return loan_service.return_loan(self.db, ReturnRequest(loan_id=loan.id, weight_after=Decimal(weight), is_empty=empty), user or self.users[0])

    def test_existing_bottles_backfill_laboratory_stocks_and_recalculation_repairs_them(self):
        first, second = Laboratory(name='A'), Laboratory(name='B')
        self.db.add_all([first, second])
        self.db.flush()
        first_id, second_id, chemical_id = first.id, second.id, self.chemical.id
        self.bottles[0].laboratory_id = first_id
        self.bottles[0].status = BottleStatus.BORROWED
        self.db.add_all([
            ChemicalBottle(chemical_id=chemical_id, laboratory_id=second_id, bottle_no='EMPTY',
                           initial_weight=100, current_weight=25, status=BottleStatus.EMPTY),
            ChemicalBottle(chemical_id=chemical_id, laboratory_id=second_id, bottle_no='DELETED',
                           initial_weight=100, current_weight=100, is_deleted=True),
        ])
        self.db.commit()

        initialize_laboratory_stocks(self.engine)
        first_key, second_key = (first_id, chemical_id), (second_id, chemical_id)
        first_stock = self.db.get(LaboratoryStock, first_key)
        second_stock = self.db.get(LaboratoryStock, second_key)
        self.assertEqual((first_stock.stock, first_stock.bottle_count), (600, 1))
        self.assertEqual((second_stock.stock, second_stock.bottle_count), (0, 1))
        page = chemical_service.list_chemicals(self.db, page=1, size=10, keyword=None, category_id=None,
                                               low_stock=None, laboratory_id=second_id, inventory_only=True)
        self.assertEqual([(row.id, row.stock) for row in page.items], [(chemical_id, 0)])

        first_stock.stock = Decimal('550')
        self.db.commit()
        initialize_laboratory_stocks(self.engine)
        self.assertEqual(chemical_service.get_chemical_in_scope(self.db, chemical_id, first_id).stock, 550)
        self.assertEqual(stock_service.get_stock_check(self.db, chemical_id, laboratory_id=first_id).diff, 50)
        result = stock_service.recalc_stock(self.db, chemical_id, laboratory_id=first_id)
        self.assertEqual((result.old_stock, result.new_stock, result.diff), (550, 600, 50))

        self.db.delete(self.db.get(LaboratoryStock, second_key))
        self.db.get(LaboratoryStock, first_key).bottle_count = 7
        self.chemical.stock = Decimal('1100')
        self.db.commit()
        result = stock_service.recalc_all_stocks(self.db)
        self.assertEqual((result.changed, result.items[0].new_stock), (1, 1200))
        self.assertEqual(self.db.get(LaboratoryStock, first_key).bottle_count, 1)
        self.assertEqual(self.db.get(LaboratoryStock, second_key).bottle_count, 1)

    def test_scoped_inventory_writes_keep_the_bottle_count_and_weight_in_sync(self):
        laboratory = Laboratory(name='A')
        self.db.add(laboratory)
        self.db.commit()
        lab_id, chemical_id = laboratory.id, self.chemical.id
        inbound = StockInRequest(chemical_id=chemical_id, bottle_no='A0', gross_weight=100, tare_weight=10)
        key = (lab_id, chemical_id)

        stock_service.stock_in(self.db, inbound, self.users[0], laboratory_id=lab_id, commit=False)
        self.db.rollback()
        self.assertIsNone(self.db.get(LaboratoryStock, key))

        received = stock_service.stock_in(self.db, inbound, self.users[0], laboratory_id=lab_id)
        bottle_id = received.bottle.id
        self.assertEqual((received.record.before_stock, received.record.after_stock), (0, 100))
        stock_service.update_bottle(self.db, chemical_id, bottle_id, BottleUpdate(current_weight=90), laboratory_id=lab_id)
        self.assertEqual(self.db.get(LaboratoryStock, key).stock, 90)

        removed = stock_service.stock_out(self.db, StockOutRequest(bottle_no='A0', weight_before=90, weight_after=10),
                                          self.users[0], laboratory_id=lab_id)
        self.assertEqual((removed.record.before_stock, removed.record.after_stock), (90, 0))
        summary = self.db.get(LaboratoryStock, key)
        self.assertEqual((summary.stock, summary.bottle_count), (0, 1))
        stock_service.delete_bottle(self.db, chemical_id, bottle_id, laboratory_id=lab_id)
        self.assertEqual((summary.stock, summary.bottle_count, self.chemical.stock), (0, 0, 1200))
        page = chemical_service.list_chemicals(self.db, page=1, size=10, keyword=None, category_id=None,
                                               low_stock=None, laboratory_id=lab_id, inventory_only=True)
        self.assertEqual(page.total, 0)

    def test_borrow_is_durable_releases_other_bottles_and_preserves_inventory(self):
        first = self.borrow()
        with Session(self.engine) as another_terminal:
            self.assertEqual(loan_service.list_loans(another_terminal).items[0].id, first.id)
        self.db.expire_all()
        self.assertEqual(loan_service.list_loans(self.db).total, 1)
        self.assertEqual(self.db.get(ChemicalBottle, first.bottle_id).status, BottleStatus.BORROWED)
        self.assertEqual(self.chemical.stock, Decimal('1200'))
        self.assertEqual(stock_service.get_stock_check(self.db, self.chemical.id).diff, 0)
        second = self.borrow('B1', self.users[1])
        self.assertNotEqual(first.id, second.id)
        with self.assertRaises(HTTPException) as caught: self.borrow()
        self.assertEqual(caught.exception.status_code, 409)

    def test_inbound_duplicate_variety_has_its_own_message(self):
        duplicate = ChemicalCreate(
            chinese_name=self.chemical.chinese_name, cas_no=self.chemical.cas_no,
            category_id=self.chemical.category_id, unit=self.chemical.unit,
        )
        with self.assertRaises(HTTPException) as caught:
            stock_service.stock_in(self.db, StockInRequest(new_chemical=duplicate, bottle_no='B2', gross_weight=500), self.users[0])
        self.assertEqual((caught.exception.status_code, caught.exception.detail), (400, '该化学品已入库'))

        with self.assertRaises(HTTPException) as catalog_error:
            chemical_service.create_chemical(self.db, duplicate)
        self.assertEqual(catalog_error.exception.detail, '已存在相同 CAS 号、规格、纯度的化学品')

        inbound = stock_service.stock_in(
            self.db, StockInRequest(chemical_id=self.chemical.id, bottle_no='B2', gross_weight=500), self.users[0]
        )
        self.assertEqual(inbound.record.chemical_id, self.chemical.id)

    def test_teacher_and_admin_can_return_on_behalf_of_student(self):
        student = next(user for user in self.users if user.role == UserRole.STUDENT)
        for operator in (user for user in self.users if user.role != UserRole.STUDENT):
            loan = self.borrow(user=student)
            returned = self.finish(loan, weight='600', user=operator)
            self.assertEqual(returned.borrower_id, student.id)
            self.assertEqual(returned.returned_by_id, operator.id)
            self.assertEqual(returned.quantity, 0)
            self.assertEqual(loan_service.list_loans(self.db).total, 0)

    def test_return_settles_once_and_disappears_from_active_list(self):
        request = uuid4()
        loan = self.borrow(request=request)
        self.assertEqual(self.borrow(request=request).id, loan.id)
        result = self.finish(loan, user=self.users[1])
        self.assertEqual(result.quantity, 20)
        self.assertEqual(self.chemical.stock, Decimal('1180'))
        record = self.db.get(StockRecord, result.stock_record_id)
        self.assertEqual(record.operator_id, loan.borrower_id)
        self.assertEqual(loan_service.list_loans(self.db).total, 0)
        self.assertEqual(loan_service.list_loans(self.db, active_only=False).total, 1)
        self.finish(loan, user=self.users[1])
        self.assertEqual(self.db.scalar(select(func.count()).select_from(StockRecord)), 1)
        new = self.borrow(weight='580')
        self.finish(loan, user=self.users[1])
        self.assertEqual(loan_service.list_loans(self.db).items[0].id, new.id)
        self.assertEqual(self.chemical.stock, Decimal('1180'))

    def test_empty_without_known_tare_can_be_explicitly_registered(self):
        self.bottles[0].tare_weight = 0; self.db.commit()
        loan = self.borrow()
        result = self.finish(loan, weight='100', empty=True)
        self.assertTrue(result.is_empty)
        self.assertEqual(self.bottles[0].status, BottleStatus.EMPTY)
        self.assertEqual(self.chemical.stock, Decimal('600'))
        record = self.db.get(StockRecord, result.stock_record_id)
        self.assertEqual(record.quantity, Decimal('500'))
        self.assertEqual(record.residual_weight, Decimal('100'))
        self.assertEqual(loan_service.list_loans(self.db).total, 0)

    def test_invalid_return_and_failed_commit_preserve_pending_loan(self):
        loan = self.borrow()
        for weight in ['601', '99']:
            with self.assertRaises(HTTPException): self.finish(loan, weight=weight)
            self.assertEqual(loan_service.list_loans(self.db).total, 1)
        with patch.object(self.db, 'commit', side_effect=RuntimeError('transaction failed')):
            with self.assertRaises(RuntimeError): self.finish(loan)
        self.assertEqual(loan_service.list_loans(self.db).total, 1)
        self.assertEqual(self.bottles[0].status, BottleStatus.BORROWED)
        self.assertEqual(self.chemical.stock, Decimal('1200'))
        self.assertEqual(self.db.scalar(select(func.count()).select_from(StockRecord)), 0)

    def test_bottle_corrections_update_stock_and_reject_duplicate_or_invalid_values(self):
        chemical_id = self.chemical.id
        bottle_id = self.bottles[0].id
        changed = stock_service.update_bottle(self.db, chemical_id, bottle_id, BottleUpdate(
            bottle_no='B-NEW', tare_weight='80.1234', initial_weight='500',
            current_weight='400.4321', remark='已核对',
        ))
        self.assertEqual(changed.bottle_no, 'B-NEW')
        self.assertEqual(changed.remark, '已核对')
        self.assertAlmostEqual(changed.net_weight, 320.3087)
        self.assertEqual(self.chemical.stock, Decimal('1000.4321'))
        self.assertEqual(stock_service.get_stock_check(self.db, chemical_id).diff, 0)

        for change, status in [(BottleUpdate(bottle_no='B1'), 409), (BottleUpdate(current_weight='1'), 400)]:
            with self.assertRaises(HTTPException) as caught:
                stock_service.update_bottle(self.db, chemical_id, bottle_id, change)
            self.assertEqual(caught.exception.status_code, status)
            self.assertEqual(self.chemical.stock, Decimal('1000.4321'))

        stock_service.update_bottle(self.db, chemical_id, bottle_id, BottleUpdate(status='scrapped'))
        self.assertEqual(self.chemical.stock, Decimal('600'))
        stock_service.update_bottle(self.db, chemical_id, bottle_id, BottleUpdate(status='in_stock', remark=None))
        self.assertEqual(self.chemical.stock, Decimal('1000.4321'))
        self.assertIsNone(self.bottles[0].remark)

    def test_bottle_deletion_preserves_history_and_blocks_reuse(self):
        loan = self.borrow()
        chemical_id = self.chemical.id
        with self.assertRaises(HTTPException) as caught:
            stock_service.update_bottle(self.db, chemical_id, loan.bottle_id, BottleUpdate(remark='核对'))
        self.assertEqual(caught.exception.status_code, 409)
        with self.assertRaises(HTTPException) as caught:
            stock_service.delete_bottle(self.db, chemical_id, loan.bottle_id)
        self.assertEqual(caught.exception.status_code, 409)
        result = self.finish(loan)

        with patch.object(self.db, 'commit', side_effect=RuntimeError('transaction failed')):
            with self.assertRaises(RuntimeError):
                stock_service.delete_bottle(self.db, chemical_id, loan.bottle_id)
        self.assertEqual(self.chemical.stock, Decimal('1180'))
        self.assertFalse(self.bottles[0].is_deleted)

        stock_service.delete_bottle(self.db, chemical_id, loan.bottle_id)
        self.assertEqual(self.chemical.stock, Decimal('600'))
        self.assertEqual([bottle.bottle_no for bottle in stock_service.list_bottles(self.db, chemical_id)], ['B1'])
        self.assertEqual(stock_service.recalc_stock(self.db, chemical_id).new_stock, 600)
        self.assertEqual(stock_service.list_records(self.db, page=1, size=10).items[0].bottle_no, 'B0')
        self.assertEqual(self.finish(loan).stock_record_id, result.stock_record_id)
        with self.assertRaises(HTTPException):
            stock_service.get_bottle_or_404(self.db, 'B0')
        with self.assertRaises(HTTPException):
            self.borrow()
        with self.assertRaises(HTTPException):
            stock_service.stock_out(self.db, StockOutRequest(bottle_no='B0', weight_before=500, weight_after=450),
                                    self.users[0])
        with self.assertRaises(HTTPException):
            stock_service.stock_in(self.db, StockInRequest(chemical_id=chemical_id, bottle_no='B0', gross_weight=500),
                                   self.users[0])

    def test_active_bottle_unique_constraint_and_delete_guard(self):
        loan = self.borrow()
        self.db.add(ChemicalLoan(request_id=str(uuid4()), chemical_id=self.chemical.id, bottle_id=loan.bottle_id,
                                 active_bottle_id=loan.bottle_id, borrower_id=self.users[1].id, weight_before=Decimal('600')))
        with self.assertRaises(IntegrityError): self.db.commit()
        self.db.rollback()
        with self.assertRaises(HTTPException): chemical_service.delete_chemical(self.db, self.chemical.id)
        self.db.rollback()
        self.assertEqual(loan_service.list_loans(self.db).total, 1)

    def test_pagination_and_variety_filter(self):
        first_loan = self.borrow()
        second_loan = self.borrow('B1')
        first = loan_service.list_loans(self.db, page=1, size=1)
        second = loan_service.list_loans(self.db, page=2, size=1)
        self.assertEqual(first.total, 2)
        self.assertNotEqual(first.items[0].id, second.items[0].id)
        self.assertEqual(loan_service.list_loans(self.db, chemical_id=999).total, 0)
        self.assertEqual([loan.id for loan in loan_service.list_loans(self.db, bottle_no='B1').items], [second_loan.id])
        self.assertEqual(loan_service.list_loans(self.db, bottle_no='missing').total, 0)
        self.finish(first_loan)
        self.assertEqual(loan_service.list_loans(self.db, bottle_no='B0').total, 0)
        self.assertEqual(loan_service.list_loans(self.db, bottle_no='B0', active_only=False).total, 1)

    def test_http_endpoints_apply_resolved_roles_and_require_authentication(self):
        app = FastAPI()
        app.include_router(stock_router, prefix='/stock')

        def database():
            yield self.db

        app.dependency_overrides[get_db] = database

        async def request(method, path, body=None, query='', verification=None):
            sent = []
            consumed = False
            payload = json.dumps(body).encode() if body is not None else b''
            headers = [(b'content-type', b'application/json')]
            if verification:
                headers.append((b'x-stock-face-verification', verification.encode()))
            async def receive():
                nonlocal consumed
                if consumed:
                    await asyncio.Event().wait()
                consumed = True
                return {'type': 'http.request', 'body': payload, 'more_body': False}
            async def send(message):
                sent.append(message)
            await asyncio.wait_for(app({'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'}, 'http_version': '1.1', 'method': method,
                       'scheme': 'http', 'path': path, 'raw_path': path.encode(), 'query_string': query.encode(),
                       'headers': headers, 'server': ('test', 80), 'client': ('test', 1)}, receive, send), timeout=10)
            status = next(message['status'] for message in sent if message['type'] == 'http.response.start')
            data = b''.join(message.get('body', b'') for message in sent if message['type'] == 'http.response.body')
            return status, json.loads(data)

        def authorize_stock(user, operation):
            with patch('app.services.face_service.confirm_identity', return_value='test-face-version'):
                return stock_operation.issue(self.db, LaboratoryAccess(user, None, user.role), operation, 'photo')

        for user in self.users:
            app.dependency_overrides[laboratory_read_access] = lambda: LaboratoryAccess(user, None, user.role)
            with patch('app.services.face_service.is_verified', return_value=True):
                status, loan = asyncio.run(request('POST', '/stock/borrow', {
                    'request_id': str(uuid4()), 'bottle_no': 'B0', 'weight_before': 600},
                    verification=authorize_stock(user, 'borrow')))
                self.assertEqual(status, 201)
                status, active = asyncio.run(request('GET', '/stock/loans'))
                self.assertEqual(status, 200); self.assertEqual(active['total'], 1)
                status, ended = asyncio.run(request('POST', '/stock/return', {'loan_id': loan['id'], 'weight_after': 600},
                                                   verification=authorize_stock(user, 'return')))
                self.assertEqual(status, 200); self.assertEqual(ended['status'], 'returned')
        with patch('app.services.face_service.is_verified', return_value=False):
            status, _ = asyncio.run(request('POST', '/stock/borrow', {
                'request_id': str(uuid4()), 'bottle_no': 'B0', 'weight_before': 600}))
            self.assertEqual(status, 403)

        first_student = next(user for user in self.users if user.role == UserRole.STUDENT)
        second_student = User(username='another_student', password_hash='test', role=UserRole.STUDENT)
        self.db.add(second_student)
        self.db.commit()
        first = self.borrow('B0', first_student)
        second = self.borrow('B1', second_student)
        for student, own, other in [(first_student, first, second), (second_student, second, first)]:
            app.dependency_overrides[laboratory_read_access] = lambda: LaboratoryAccess(student, None, student.role)
            query = f'chemical_id={own.chemical_id}&size=1&borrower_id={other.borrower_id}'
            status, page = asyncio.run(request('GET', '/stock/loans', query=query))
            self.assertEqual(status, 200)
            self.assertEqual(page['total'], 1)
            self.assertEqual([item['id'] for item in page['items']], [own.id])
            status, scanned = asyncio.run(request('GET', '/stock/loans', query=f'bottle_no={own.bottle_no}&size=1'))
            self.assertEqual(status, 200)
            self.assertEqual([item['id'] for item in scanned['items']], [own.id])
            self.assertEqual(scanned['items'][0]['cas_no'], self.chemical.cas_no)
            status, hidden = asyncio.run(request('GET', '/stock/loans', query=f'bottle_no={other.bottle_no}&size=1'))
            self.assertEqual(status, 200)
            self.assertEqual(hidden['total'], 0)
            status, history = asyncio.run(request('GET', '/stock/loans', query='active_only=false'))
            self.assertEqual(status, 200)
            self.assertIn(own.id, [item['id'] for item in history['items']])
            self.assertTrue(all(item['borrower_id'] == student.id for item in history['items']))
            with patch('app.services.face_service.is_verified', return_value=True):
                status, error = asyncio.run(request('POST', '/stock/return', {'loan_id': other.id, 'weight_after': 600},
                                                   verification=authorize_stock(student, 'return')))
                self.assertEqual(status, 404)
                self.assertEqual(error['detail'], '领用记录不存在')
        for user in (user for user in self.users if user.role != UserRole.STUDENT):
            app.dependency_overrides[laboratory_read_access] = lambda: LaboratoryAccess(user, None, user.role)
            status, active = asyncio.run(request('GET', '/stock/loans'))
            self.assertEqual(status, 200)
            self.assertEqual(active['total'], 2)
            self.assertEqual({item['id'] for item in active['items']}, {first.id, second.id})

        app.dependency_overrides.pop(laboratory_read_access)
        status, _ = asyncio.run(request('GET', '/stock/loans'))
        self.assertEqual(status, 401)


if __name__ == '__main__':
    unittest.main()
