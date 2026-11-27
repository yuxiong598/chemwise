"""Exercise administrator setup and scale settings with an isolated database."""
import asyncio
import base64
import json
import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import unquote, urlencode, urlsplit
from uuid import uuid4

import jwt
from fastapi import FastAPI, HTTPException
from openpyxl import load_workbook
from sqlalchemy import DefaultClause, MetaData, create_engine, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.v1.endpoints import auth, balance, bottles, chemicals, laboratories, ocr, stock, users
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import create_access_token, decode_access_token, hash_password
from app.models import (
    Chemical, ChemicalBottle, ChemicalCategory, ChemicalLoan, LaboratoryMember, OcrRecord, StockRecord,
    User, UserFace, UserRole,
)
from app.services.ocr_queue import ocr_queue
from app.utils.init_db import migrate_laboratory_account_status


class LaboratorySetupTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite+pysqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        self.addCleanup(engine.dispose)
        self.engine = engine
        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            cloned = table.to_metadata(metadata)
            for column in cloned.columns:
                if column.server_default is not None and "ON UPDATE" in str(column.server_default.arg):
                    column.server_default = DefaultClause(text("CURRENT_TIMESTAMP"))
        metadata.create_all(engine)
        with Session(engine) as db:
            password_hash = hash_password("tested-password")
            admin = User(username="admin", real_name="王宁", role=UserRole.ADMIN, password_hash=password_hash)
            teacher = User(username="teacher", real_name="王宁", user_no="T01",
                           role=UserRole.TEACHER, password_hash=password_hash)
            student = User(username="student", real_name="王宁", user_no="S01",
                           role=UserRole.STUDENT, password_hash=password_hash)
            db.add_all([admin, teacher, student])
            db.flush()
            self.admin_id, self.teacher_id, self.student_id = admin.id, teacher.id, student.id
            db.commit()

        def get_test_db():
            with Session(engine) as db:
                yield db

        self.app = FastAPI()
        self.app.include_router(laboratories.router, prefix="/laboratories")
        self.app.include_router(balance.router, prefix="/balance")
        self.app.include_router(auth.router, prefix="/auth")
        self.app.include_router(stock.router, prefix="/stock")
        self.app.include_router(bottles.router, prefix="/bottles")
        self.app.include_router(chemicals.router, prefix="/chemicals")
        self.app.include_router(users.router, prefix="/users")
        self.app.include_router(ocr.router, prefix="/ocr")
        self.app.dependency_overrides[get_db] = get_test_db

    def request(self, method, url, body=None, *, user=None, laboratory_id=None, token=None, verification=None):
        url = urlsplit(url)
        token = token if token is not None else create_access_token(user if user is not None else self.admin_id)
        headers = [(b"authorization", f"Bearer {token}".encode()), (b"content-type", b"application/json")]
        if laboratory_id is not None:
            headers.append((b"x-laboratory-id", str(laboratory_id).encode()))
        if verification:
            headers.append((b"x-stock-face-verification", verification.encode()))
        sent = []
        consumed = False

        async def receive():
            nonlocal consumed
            if consumed:
                await asyncio.Event().wait()
            consumed = True
            return {"type": "http.request", "body": json.dumps(body).encode() if body is not None else b""}

        async def send(message):
            sent.append(message)

        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"}, "http_version": "1.1",
                 "scheme": "https", "method": method, "path": url.path, "raw_path": url.path.encode(),
                 "query_string": url.query.encode(), "server": ("test", 443), "client": ("test", 1), "headers": headers}
        asyncio.run(asyncio.wait_for(self.app(scope, receive, send), timeout=10))
        data = b"".join(message.get("body", b"") for message in sent)
        response_headers = dict(sent[0]["headers"])
        if response_headers.get(b"content-type", b"").startswith(b"application/json") and data:
            data = json.loads(data)
        return sent[0]["status"], None if data == b"" else data, response_headers

    def create_lab(self, name):
        status, lab, _ = self.request("POST", "/laboratories", {"name": name})
        self.assertEqual(status, 201)
        return lab["id"]

    def terminal_login(self, name):
        status, result, _ = self.request("POST", "/auth/laboratory-login", {
            "username": name, "password": "tested-password",
        })
        self.assertEqual(status, 200, result)
        return result["access_token"]

    def configure_terminal(self, lab, name):
        self.assertEqual(self.request("PUT", f"/laboratories/{lab}/account", {
            "username": name, "password": "tested-password",
        })[:2], (200, {"username": name, "enabled": True}))
        return self.terminal_login(name)

    def test_create_laboratory_can_save_account_in_same_request(self):
        account = {"username": " terminal-a ", "password": "tested-password"}
        status, laboratory, _ = self.request("POST", "/laboratories", {"name": "A", "account": account})
        self.assertEqual(status, 201)
        self.assertEqual(set(laboratory), {"id", "name"})
        token = self.terminal_login("terminal-a")
        self.assertEqual(self.request("GET", "/auth/session", token=token)[1]["laboratory"]["id"], laboratory["id"])

        self.assertEqual(self.request("POST", "/laboratories", {"name": "B", "account": account})[0], 409)
        self.assertEqual(self.request("POST", "/laboratories", {"name": "C", "account": {"username": "terminal-c"}})[0], 422)
        self.assertEqual(self.request("GET", "/laboratories")[1], [
            {**laboratory, "account_username": "terminal-a", "account_enabled": True},
        ])

    def test_existing_laboratory_accounts_default_to_enabled_after_migration(self):
        engine = create_engine("sqlite+pysqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE laboratory_account (laboratory_id INTEGER PRIMARY KEY)"))
            connection.execute(text("INSERT INTO laboratory_account (laboratory_id) VALUES (1)"))
        migrate_laboratory_account_status(engine)
        migrate_laboratory_account_status(engine)
        with engine.connect() as connection:
            self.assertEqual(connection.scalar(text("SELECT enabled FROM laboratory_account WHERE laboratory_id = 1")), 1)

    def test_laboratory_account_status_password_reset_and_deletion(self):
        lab = self.create_lab("A")
        status_path = f"/laboratories/{lab}/account/status"
        password_path = f"/laboratories/{lab}/account/password"
        token = self.configure_terminal(lab, "terminal-a")
        login = {"username": "terminal-a", "password": "tested-password"}
        self.assertEqual(self.request("PATCH", status_path, {"enabled": False}, user=self.teacher_id)[0], 403)
        self.assertEqual(self.request("PATCH", status_path, {"enabled": False})[:2],
                         (200, {"username": "terminal-a", "enabled": False}))
        self.assertEqual(self.request("GET", "/auth/session", token=token)[0], 401)
        self.assertEqual(self.request("POST", "/auth/laboratory-login", login)[0], 403)
        self.assertEqual(self.request("PATCH", password_path, {"password": "changed-password"})[:2],
                         (200, {"username": "terminal-a", "enabled": False}))
        self.assertEqual(self.request("PATCH", status_path, {"enabled": True})[0], 200)
        self.assertEqual(self.request("GET", "/auth/session", token=token)[0], 401)
        self.assertEqual(self.request("POST", "/auth/laboratory-login", login)[0], 401)
        status, session, _ = self.request("POST", "/auth/laboratory-login", {**login, "password": "changed-password"})
        self.assertEqual(status, 200)
        self.assertEqual(self.request("DELETE", f"/laboratories/{lab}")[0], 204)
        self.assertEqual(self.request("GET", "/auth/session", token=session["access_token"])[0], 401)

    def test_user_search_filters_by_lab_membership_with_other_filters_and_pagination(self):
        first, second = self.create_lab("A"), self.create_lab("B")
        for lab, user, role in ((first, self.student_id, "student"), (first, self.teacher_id, "teacher"),
                                (second, self.teacher_id, "student")):
            self.assertEqual(self.request("PUT", f"/laboratories/{lab}/members/{user}", {"role": role})[0], 200)
        status, page, _ = self.request("GET", f"/users?laboratory_id={first}&size=1")
        self.assertEqual((status, page["total"], len(page["items"])), (200, 2, 1))
        page = self.request("GET", f"/users?laboratory_id={second}")[1]
        self.assertEqual([row["id"] for row in page["items"]], [self.teacher_id])
        page = self.request("GET", f"/users?laboratory_id={first}&role=student&status=1&keyword=S01")[1]
        self.assertEqual([row["id"] for row in page["items"]], [self.student_id])
        self.assertEqual(self.request("GET", "/users")[1]["total"], 3)

    def test_admin_can_delete_unused_user_and_clear_face_and_memberships(self):
        lab = self.create_lab("A")
        self.request("PUT", f"/laboratories/{lab}/members/{self.student_id}", {"role": "student"})
        with Session(self.engine) as db:
            db.add(UserFace(user_id=self.student_id, embedding=[1.0], version="test-face"))
            db.commit()
        path = f"/users/{self.student_id}"
        self.assertEqual(self.request("DELETE", path, user=self.teacher_id)[0], 403)
        self.assertEqual(self.request("DELETE", f"/users/{self.admin_id}")[0], 400)
        self.assertEqual(self.request("DELETE", path)[0], 204)
        self.assertEqual(self.request("GET", "/users/me", user=self.student_id)[0], 401)
        with Session(self.engine) as db:
            self.assertIsNone(db.get(User, self.student_id))
            self.assertIsNone(db.get(LaboratoryMember, (lab, self.student_id)))
            self.assertIsNone(db.scalar(select(UserFace.id).where(UserFace.user_id == self.student_id)))

    def authorize_stock(self, operation, **kwargs):
        with patch("app.services.face_service.confirm_identity", return_value="face-version"):
            status, result, _ = self.request("POST", "/auth/stock-face", {
                "operation": operation, "image_base64": "x" * 64,
            }, **kwargs)
        self.assertEqual(status, 200, result)
        return result["verification"]

    def test_admin_assigns_one_user_different_roles_in_two_laboratories(self):
        first, second = self.create_lab("实验室 A"), self.create_lab("实验室 B")
        self.assertEqual(self.request("POST", "/laboratories", {"name": " 实验室 A "})[0], 409)
        for laboratory_id, role in [(first, "teacher"), (second, "student")]:
            path = f"/laboratories/{laboratory_id}/members"
            self.assertEqual(self.request("PUT", f"{path}/{self.teacher_id}", {"role": role})[0], 200)
            status, members, _ = self.request("GET", path)
            self.assertEqual(status, 200)
            self.assertEqual([(row["user_id"], row["role"]) for row in members], [(self.teacher_id, role)])
        path = f"/laboratories/{first}/members/{self.teacher_id}"
        self.assertEqual(self.request("PUT", path, {"role": "student"}, user=self.teacher_id)[0], 403)
        self.assertEqual(self.request("PUT", path, {"role": "admin"})[0], 422)
        self.assertEqual(self.request("PUT", f"/laboratories/{first}/members/9999", {"role": "student"})[0], 404)

    def test_name_search_returns_distinguishable_people_and_excludes_administrators(self):
        lab = self.create_lab("A")
        path = f"/laboratories/{lab}/member-candidates?"
        query = urlencode({"name": " 王 "})
        status, people, _ = self.request("GET", path + query)
        self.assertEqual(status, 200)
        self.assertEqual([(p["real_name"], p["username"], p["user_no"]) for p in people],
                         [("王宁", "student", "S01"), ("王宁", "teacher", "T01")])
        self.assertEqual(self.request("GET", path + urlencode({"name": "%"}))[1], [])
        self.assertEqual(self.request("GET", path + query, user=self.teacher_id)[0], 403)

    def test_deleting_a_laboratory_keeps_accounts_and_other_memberships(self):
        second, first = self.create_lab("B"), self.create_lab("A")
        for laboratory_id in (first, second):
            path = f"/laboratories/{laboratory_id}/members/{self.teacher_id}"
            self.assertEqual(self.request("PUT", path, {"role": "teacher"})[0], 200)
        self.assertEqual(self.request("DELETE", f"/laboratories/{first}", user=self.teacher_id)[0], 403)
        self.assertEqual(self.request("DELETE", f"/laboratories/{first}")[0], 204)
        self.assertEqual(self.request("GET", f"/laboratories/{first}/members")[0], 404)
        self.assertEqual(self.request("GET", f"/laboratories/{second}/members")[1][0]["user_id"], self.teacher_id)
        replacement = self.create_lab("A")
        self.assertNotEqual(first, replacement)

    def test_account_scope_selects_scale_settings_and_respects_membership(self):
        first, second = self.create_lab("A"), self.create_lab("B")
        self.assertEqual(self.request("PUT", f"/laboratories/{first}/members/{self.teacher_id}", {"role": "teacher"})[0], 200)
        for laboratory_id, rate in [(first, 1200), (second, 4800)]:
            self.assertEqual(self.request("PUT", f"/balance/settings?laboratory_id={laboratory_id}", {"baudrate": rate})[0], 200)
        self.assertEqual(self.request("GET", "/balance/settings", user=self.teacher_id)[1]["baudrate"], 1200)
        self.assertEqual(self.request("GET", f"/balance/settings?laboratory_id={second}")[1]["baudrate"], 4800)
        self.assertEqual(self.request("GET", f"/balance/settings?laboratory_id={second}", user=self.teacher_id)[0], 403)
        self.assertEqual(self.request("GET", "/balance/settings")[0], 422)

    def test_password_login_returns_independent_membership_roles(self):
        first, second = self.create_lab("A"), self.create_lab("B")
        for lab, role in ((first, "teacher"), (second, "student")):
            self.request("PUT", f"/laboratories/{lab}/members/{self.teacher_id}", {"role": role})
        status, session, _ = self.request("POST", "/auth/login", {"username": "teacher", "password": "tested-password"})
        self.assertEqual(status, 200)
        self.assertEqual(session["context"]["laboratories"], [
            {"id": first, "name": "A", "role": "teacher"}, {"id": second, "name": "B", "role": "student"},
        ])

    def test_face_login_identifies_account_without_authorizing_stock(self):
        lab = self.create_lab("A")
        self.request("PUT", f"/laboratories/{lab}/members/{self.teacher_id}", {"role": "teacher"})
        with Session(self.engine) as db:
            for user, embedding in ((self.teacher_id, [1.0, 0.0]), (self.student_id, [0.0, 1.0])):
                db.get(User, user).face_registered = True
                db.add(UserFace(user_id=user, version="face-version", embedding=embedding))
            db.commit()
        self.assertEqual(self.request("POST", "/auth/login", {
            "username": "student", "password": "tested-password",
        })[0], 401)
        self.assertEqual(self.request("GET", "/auth/session", user=self.student_id)[0], 401)
        with patch("app.services.face_service.face_engine.feature", return_value=[0.0, 1.0]):
            self.assertEqual(self.request("POST", "/auth/face-login", {"image_base64": "x" * 64})[0], 403)
        with patch("app.services.face_service.face_engine.feature", return_value=[1.0, 0.0]):
            status, login, _ = self.request("POST", "/auth/face-login", {"image_base64": "x" * 64}, token="")
        self.assertEqual(status, 200)
        self.assertEqual(login["user"]["id"], self.teacher_id)
        self.assertEqual(login["login_method"], "face")
        self.assertFalse(login["face_verified"])
        self.assertNotIn("face_version", decode_access_token(login["access_token"]))
        self.assertEqual(login["context"]["laboratories"][0]["id"], lab)
        status, _, headers = self.request("POST", "/stock/borrow", {
            "bottle_no": "TEST", "weight_before": 100, "request_id": str(uuid4()),
        }, token=login["access_token"], laboratory_id=lab)
        self.assertEqual(status, 403)
        self.assertEqual(headers[b"x-stock-face-verification"], b"required")

    def test_laboratory_account_cannot_manage_and_password_reset_revokes_existing_sessions(self):
        first, second = self.create_lab("A"), self.create_lab("B")
        terminal = self.configure_terminal(first, "terminal-a")
        path = f"/laboratories/{first}/account"
        self.assertEqual(self.request("GET", path, user=self.teacher_id)[0], 403)
        self.assertEqual(self.request("GET", path, token=terminal)[0], 403)
        self.assertEqual(self.request("GET", "/users", token=terminal)[0], 403)
        self.assertEqual(self.request("GET", "/stock/records", token=terminal)[0], 403)
        self.assertEqual(self.request("GET", "/balance/settings", token=terminal, laboratory_id=second)[0], 403)
        self.assertEqual(self.request("GET", "/auth/session", token=terminal)[1]["laboratory"]["id"], first)
        self.assertEqual(self.request("POST", "/auth/stock-face", {
            "operation": "inbound", "image_base64": "x" * 64,
        }, token=terminal)[0], 403)
        self.assertEqual(self.request("PUT", f"/laboratories/{second}/account", {
            "username": "terminal-a", "password": "tested-password",
        })[0], 409)
        self.assertEqual(self.request("PUT", path, {
            "username": "terminal-a", "password": "new-password",
        })[0], 200)
        self.assertEqual(self.request("GET", "/auth/session", token=terminal)[0], 401)
        self.assertEqual(self.request("POST", "/auth/laboratory-login", {
            "username": "terminal-a", "password": "tested-password",
        })[0], 401)
        self.assertEqual(self.request("POST", "/auth/laboratory-login", {
            "username": "terminal-a", "password": "new-password",
        })[0], 200)
        self.assertEqual(self.request("POST", "/users", {
            "username": "new-student", "real_name": "学生", "role": "student",
        })[0], 201)

    def test_terminal_ocr_record_is_bound_to_one_face_verification(self):
        laboratory = self.create_lab("A")
        terminal = self.configure_terminal(laboratory, "terminal-a")
        self.request("PUT", f"/laboratories/{laboratory}/members/{self.student_id}", {"role": "student"})
        with Session(self.engine) as db:
            db.get(User, self.student_id).face_registered = True
            db.add(UserFace(user_id=self.student_id, version="face-version", embedding=[1.0, 0.0]))
            db.commit()
        with patch("app.services.face_service.face_engine.feature", return_value=[1.0, 0.0]):
            first = self.authorize_stock("borrow", token=terminal)
            second = self.authorize_stock("borrow", token=terminal)
        request_id = str(uuid4())
        body = {"request_id": request_id, "image_base64": base64.b64encode(b"\xff\xd8\xff" + b"0" * 32).decode()}
        self.assertEqual(self.request("POST", "/ocr", body, token=terminal)[0], 403)
        with (TemporaryDirectory() as tmp, patch.object(settings, "DEEPSEEK_API_KEY", "isolated-test"),
              patch.object(ocr_queue, "running", True), patch.object(ocr_queue, "upload_dir", Path(tmp))):
            status, job, _ = self.request("POST", "/ocr", body, token=terminal, verification=first)
            self.assertEqual(status, 202)
            path = f"/ocr/{job['id']}"
            self.assertEqual(self.request("GET", path, token=terminal, verification=first)[0], 200)
            self.assertEqual(self.request("GET", path, token=terminal, verification=second)[0], 404)
            self.assertEqual(self.request("POST", "/ocr", body, token=terminal, verification=second)[0], 409)
            self.assertEqual(self.request("GET", f"/ocr/by-request/{request_id}", token=terminal, verification=second)[1],
                             None)
            self.assertEqual(self.request("POST", f"{path}/discard", token=terminal, verification=first)[1]["status"],
                             "discarded")
            with Session(self.engine) as db:
                self.assertEqual(db.get(OcrRecord, job["id"]).operator_id, self.student_id)

    def test_admin_has_all_laboratories_and_old_terminal_credentials_are_rejected(self):
        laboratory = self.create_lab("A")
        credentials = {"username": "admin", "password": "tested-password"}
        status, login, _ = self.request("POST", "/auth/login", credentials)
        self.assertEqual(status, 200)
        self.assertEqual(login["context"]["laboratories"], [{"id": laboratory, "name": "A", "role": "admin"}])
        self.assertEqual(self.request("GET", "/laboratories", token=login["access_token"])[0], 200)
        claims = decode_access_token(login["access_token"])
        old_token = jwt.encode({**claims, "terminal_session": "retired"}, settings.JWT_SECRET_KEY,
                               algorithm=settings.JWT_ALGORITHM)
        self.assertEqual(self.request("GET", "/laboratories", token=old_token)[0], 401)
        self.assertEqual(self.request("POST", "/auth/refresh", token=old_token)[0], 404)

    def test_teacher_changes_require_matching_their_face_for_each_request(self):
        first, second = self.create_lab("A"), self.create_lab("B")
        for lab, role in ((first, "teacher"), (second, "student")):
            self.request("PUT", f"/laboratories/{lab}/members/{self.teacher_id}", {"role": role})
        self.assertEqual(self.request("GET", f"/laboratories/{first}/members", user=self.teacher_id)[0], 403)
        with patch("app.services.face_service.is_verified", return_value=True):
            self.assertEqual(self.request("GET", f"/laboratories/{first}/members", user=self.teacher_id)[0], 200)
            self.assertEqual(self.request("GET", f"/laboratories/{second}/members", user=self.teacher_id)[0], 403)
        path = f"/laboratories/{first}/members/{self.student_id}"
        image = "x" * 64
        self.assertEqual(self.request("PUT", path, {"role": "student"}, user=self.teacher_id)[0], 403)
        confirmed = []
        def confirm_identity(db, user, photo):
            if photo != image:
                raise HTTPException(403, "人脸与当前登录账号不一致")
            confirmed.append((user.id, photo))
            return "version"

        with patch("app.services.face_service.confirm_identity", side_effect=confirm_identity):
            self.assertEqual(self.request("PUT", path, {"role": "student", "image_base64": "y" * 64},
                                          user=self.teacher_id)[0], 403)
            self.assertEqual(self.request("PUT", path, {"role": "student", "image_base64": image}, user=self.teacher_id)[0], 200)
            status, changed, _ = self.request("PUT", path, {"role": "teacher", "image_base64": image},
                                              user=self.teacher_id)
            self.assertEqual((status, changed["role"]), (200, "teacher"))
            self.assertEqual(self.request("PUT", f"/laboratories/{second}/members/{self.student_id}",
                                          {"role": "teacher", "image_base64": image}, user=self.teacher_id)[0], 403)
            self.assertEqual(self.request("DELETE", path, user=self.teacher_id)[0], 403)
            self.assertEqual(self.request("DELETE", path, {"image_base64": image}, user=self.teacher_id)[0], 204)
        self.assertEqual(confirmed, [(self.teacher_id, image)] * 3)

    def test_pending_view_filters_assigned_lab_and_excludes_legacy_and_closed_loans(self):
        first, second = self.create_lab("A"), self.create_lab("B")
        self.request("PUT", f"/laboratories/{first}/members/{self.teacher_id}", {"role": "teacher"})
        with Session(self.engine) as db:
            category = ChemicalCategory(name="测试")
            db.add(category)
            db.flush()
            chemical = Chemical(chinese_name="测试品种", category_id=category.id, stock=400)
            db.add(chemical)
            db.flush()
            for index, (lab, is_active) in enumerate(((first, True), (second, True), (None, True), (first, False))):
                bottle = ChemicalBottle(chemical_id=chemical.id, bottle_no=f"TEST-{index}",
                                        initial_weight=100, current_weight=100)
                db.add(bottle)
                db.flush()
                db.add(ChemicalLoan(
                    request_id=f"test-{index}", chemical_id=chemical.id, bottle_id=bottle.id,
                    laboratory_id=lab, active_bottle_id=bottle.id if is_active else None,
                    borrower_id=self.teacher_id, weight_before=100,
                ))
            db.commit()
        status, pending, _ = self.request("GET", f"/stock/laboratory-pending?laboratory_id={first}", user=self.teacher_id)
        self.assertEqual(status, 200)
        self.assertEqual(pending["total"], 1)
        self.assertEqual(pending["items"][0]["bottle_no"], "TEST-0")
        self.assertEqual(pending["items"][0]["borrower_name"], "王宁")
        self.assertNotIn("borrower_id", pending["items"][0])
        self.assertEqual(self.request("GET", f"/stock/laboratory-pending?laboratory_id={second}", user=self.teacher_id)[0], 403)

    def test_inbound_borrow_return_and_records_use_current_laboratory(self):
        first, second = self.create_lab("A"), self.create_lab("B")
        terminal = self.configure_terminal(first, "terminal-a")
        other_terminal = self.configure_terminal(second, "terminal-b")
        for lab, user, role in ((first, self.teacher_id, "teacher"), (first, self.student_id, "student"),
                                (second, self.teacher_id, "student")):
            self.request("PUT", f"/laboratories/{lab}/members/{user}", {"role": role})
        with Session(self.engine) as db:
            category = ChemicalCategory(name="测试")
            another = User(username="another-student", real_name="另一位学生", role=UserRole.STUDENT,
                           password_hash="", face_registered=True)
            db.get(User, self.student_id).face_registered = True
            db.add_all([category, another])
            db.flush()
            category_id = category.id
            db.add_all([
                UserFace(user_id=self.student_id, version="face-version", embedding=[1.0, 0.0]),
                UserFace(user_id=another.id, version="face-version", embedding=[0.0, 1.0]),
                LaboratoryMember(laboratory_id=first, user_id=another.id, role="student"),
            ])
            another_id = another.id
            db.commit()

        inbound = {"request_id": str(uuid4()),
                   "new_chemical": {"chinese_name": "测试品种", "category_id": category_id, "unit": "g"},
                   "bottle_no": "A-01", "gross_weight": 100}
        self.assertEqual(self.request("POST", "/stock/in", inbound, user=self.teacher_id, laboratory_id=first)[0], 403)
        with patch("app.services.face_service.is_verified", return_value=True):
            self.assertEqual(self.request("POST", "/stock/in", inbound, user=self.teacher_id, laboratory_id=second)[0], 403)
            inbound_face = self.authorize_stock("inbound", user=self.teacher_id, laboratory_id=first)
            status, received, _ = self.request("POST", "/stock/in", inbound, user=self.teacher_id, laboratory_id=first,
                                               verification=inbound_face)
            self.assertEqual(status, 201)
            self.assertEqual(self.request("POST", "/stock/in", inbound, user=self.teacher_id, laboratory_id=first,
                                          verification=inbound_face)[1], received)
            self.assertEqual(self.request("POST", "/stock/in", {**inbound, "bottle_no": "A-02"}, user=self.teacher_id,
                                          laboratory_id=first, verification=inbound_face)[0], 403)
            retry_face = self.authorize_stock("inbound", user=self.teacher_id, laboratory_id=first)
            self.assertEqual(self.request("POST", "/stock/in", {**inbound, "bottle_no": "A-02"}, user=self.teacher_id,
                                          laboratory_id=first, verification=retry_face)[0], 409)
            status, recovered, _ = self.request("POST", "/stock/in", inbound, user=self.teacher_id,
                                                laboratory_id=first, verification=retry_face)
            self.assertEqual((status, recovered), (201, received))
            chemical_id = received["record"]["chemical_id"]
            other_face = self.authorize_stock("inbound", laboratory_id=second)
            status, other, _ = self.request("POST", "/stock/in", {
                "chemical_id": chemical_id, "bottle_no": "B-01", "gross_weight": 200,
            }, laboratory_id=second, verification=other_face)
            self.assertEqual(status, 201)
            self.assertEqual(other["record"]["before_stock"], 0)
            self.assertEqual(self.request("GET", "/bottles/B-01", token=terminal)[0], 404)
            self.assertEqual(self.request("GET", "/chemicals", token=terminal, laboratory_id=second)[0], 403)
            borrowing = {
                "bottle_no": "A-01", "weight_before": 100, "request_id": str(uuid4()),
            }
            self.assertEqual(self.request("POST", "/stock/borrow", borrowing, user=self.teacher_id,
                                          laboratory_id=first, verification=inbound_face)[0], 403)
            self.assertEqual(self.request("POST", "/stock/borrow", borrowing, token=terminal)[0], 403)
            with patch("app.services.face_service.face_engine.feature", return_value=[1.0, 0.0]):
                self.assertEqual(self.request("POST", "/auth/stock-face", {
                    "operation": "borrow", "image_base64": "x" * 64,
                }, token=other_terminal)[0], 403)
                borrow_face = self.authorize_stock("borrow", token=terminal)
            for denied_token in (other_terminal, self.terminal_login("terminal-a")):
                self.assertEqual(self.request("POST", "/stock/borrow", borrowing, token=denied_token,
                                              verification=borrow_face)[0], 403)
            status, loan, _ = self.request("POST", "/stock/borrow", borrowing, token=terminal,
                                           verification=borrow_face)
            self.assertEqual(status, 201)
            self.assertEqual(loan["borrower_id"], self.student_id)
            self.assertEqual(self.request("POST", "/stock/borrow", {**borrowing, "request_id": str(uuid4())},
                                          token=terminal, verification=borrow_face)[0], 403)
            self.assertEqual(self.request("DELETE", f"/laboratories/{first}/members/{self.student_id}")[0], 409)
            _, members, _ = self.request("GET", f"/laboratories/{first}/members", user=self.teacher_id)
            self.assertEqual({row["user_id"]: row["has_pending_loans"] for row in members}, {
                self.teacher_id: False, self.student_id: True, another_id: False,
            })
            returned = {"loan_id": loan["id"], "weight_after": 80}
            self.assertEqual(self.request("GET", "/stock/loans", token=terminal)[0], 403)
            pending_url = f"/stock/laboratory-pending?laboratory_id={first}"
            pending = self.request("GET", pending_url, token=terminal)[1]
            self.assertEqual(pending["total"], 1)
            self.assertEqual(pending["items"][0]["borrower_name"], loan["borrower_name"])
            self.assertEqual(self.request("GET", pending_url, token=other_terminal)[0], 403)
            with patch("app.services.face_service.face_engine.feature", return_value=[0.0, 1.0]):
                wrong_return = self.authorize_stock("return", token=terminal)
            self.assertEqual(self.request("GET", "/stock/loans", token=terminal, verification=wrong_return)[1]["total"], 0)
            self.assertEqual(self.request("POST", "/stock/return", returned, token=terminal,
                                          verification=wrong_return)[0], 404)
            second_return = self.authorize_stock("return", laboratory_id=second)
            self.assertEqual(self.request("POST", "/stock/return", returned, laboratory_id=second,
                                          verification=second_return)[0], 404)
            return_face = self.authorize_stock("return", user=self.teacher_id, laboratory_id=first)
            self.assertEqual(self.request("POST", "/stock/return", returned, user=self.teacher_id, laboratory_id=second,
                                          verification=return_face)[0], 403)
            with patch("app.services.face_service.face_engine.feature", return_value=[1.0, 0.0]):
                own_return = self.authorize_stock("return", token=terminal)
            self.assertEqual(self.request("GET", "/stock/loans", token=terminal, verification=own_return)[1]["total"], 1)
            status, settled, _ = self.request("POST", "/stock/return", returned, token=terminal, verification=own_return)
            self.assertEqual(status, 200)
            self.assertEqual(settled["returned_by_id"], self.student_id)
            self.assertEqual(self.request("GET", "/stock/loans", token=terminal, verification=own_return)[0], 403)
            with Session(self.engine) as db:
                self.assertEqual(db.get(ChemicalLoan, loan["id"]).laboratory_id, first)
                self.assertEqual(db.scalar(select(StockRecord.operator_id).where(
                    StockRecord.laboratory_id == first, StockRecord.type == "out",
                )), self.student_id)
            _, members, _ = self.request("GET", f"/laboratories/{first}/members", user=self.teacher_id)
            self.assertTrue(all(not row["has_pending_loans"] for row in members))

        for lab, weight, bottles, count in ((first, 80, ["A-01"], 2), (second, 200, ["B-01"], 1)):
            stock_view = self.request("GET", "/chemicals?inventory_only=true", laboratory_id=lab)[1]
            self.assertEqual([row["stock"] for row in stock_view["items"]], [weight])
            bottle_view = self.request("GET", f"/chemicals/{chemical_id}/bottles", laboratory_id=lab)[1]
            self.assertEqual([row["bottle_no"] for row in bottle_view], bottles)
            self.assertEqual(self.request("GET", "/stock/records", laboratory_id=lab)[1]["total"], count)
        self.assertEqual(self.request("POST", "/stock/records/export", {"record_ids": [other["record"]["id"]]},
                                      laboratory_id=first)[0], 400)
        status, report, headers = self.request("GET", "/stock/records/export?type=in",
                                              user=self.teacher_id, laboratory_id=first)
        self.assertEqual(status, 200)
        self.assertIn("出入库记录_A_", unquote(headers[b"content-disposition"].decode()))
        with BytesIO(report) as stream, closing(load_workbook(stream, read_only=True)) as workbook:
            sheet = workbook.active
            self.assertIn(" · A", sheet["A1"].value)
            self.assertEqual([row[2] for row in sheet.iter_rows(min_row=4, values_only=True)], ["A-01"])
        status, report, headers = self.request("POST", "/stock/records/export",
                                              {"record_ids": [other["record"]["id"]]}, laboratory_id=second)
        self.assertEqual(status, 200)
        self.assertIn("出入库记录_B_", unquote(headers[b"content-disposition"].decode()))
        with BytesIO(report) as stream, closing(load_workbook(stream, read_only=True)) as workbook:
            sheet = workbook.active
            self.assertIn(" · B", sheet["A1"].value)
            self.assertEqual([row[2] for row in sheet.iter_rows(min_row=4, values_only=True)], ["B-01"])
        self.assertEqual(self.request("DELETE", f"/laboratories/{first}/members/{self.student_id}")[0], 204)
        self.assertEqual(self.request("DELETE", f"/users/{self.student_id}")[0], 409)
        self.assertEqual(self.request("DELETE", f"/users/{self.teacher_id}")[0], 409)
