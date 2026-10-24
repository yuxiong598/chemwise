"""云端转发与本地采集端隔离回归，不访问真实 COM 口或公网。"""
import unittest
import json
import socket
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, ProxyHandler, build_opener
from unittest.mock import patch

import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
from fastapi.security import HTTPAuthorizationCredentials

from app.api.v1.endpoints.balance_agent import require_agent
from app.api.v1.endpoints import balance as balance_api, balance_agent as agent_api
from app.api.deps import get_current_user
from app.core.config import settings
from app.schemas.balance import AgentPoll, BalanceConnect
from app.services.remote_balance import RemoteBalanceService
from app.services.balance_service import BalanceService
from app.services.balance_settings import BalanceSettingsStore
from app.models.user import UserRole
from app.utils.balance_agent import BalanceAgent
from test_balance import FakeSerial


class RemoteBalanceTest(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.remote = RemoteBalanceService(clock=lambda: self.now)
        self.ports = [{'port': 'COM3', 'description': 'USB balance'}]
        self.ack = None

    def poll(self, session=None, reading=None):
        result = self.remote.poll(AgentPoll(ports=self.ports, ack=self.ack, session_id=session, reading=reading))
        self.ack = result['ack']
        return result

    def test_session_freshness_ownership_and_agent_offline(self):
        with self.assertRaises(HTTPException):
            self.remote.connect(BalanceConnect(port='COM3'), 1)
        self.poll()
        first = self.remote.connect(BalanceConnect(port='COM3'), 1)
        session = first['connection_id']
        self.assertFalse(first['usable'])
        self.assertEqual(self.poll()['session_id'], session)
        data = dict(connected=True, sequence=1, weight_g=1000, stable=True, fresh=True, usable=True, kind='gross', age_seconds=0)
        self.poll(session, data)
        self.assertTrue(self.remote.read(session, 1)['usable'])
        with self.assertRaises(HTTPException):
            self.remote.read(session, 2)
        with self.assertRaises(HTTPException):
            self.remote.connect(BalanceConnect(port='COM3'), 2)
        self.now += 3
        self.poll(session, data)  # 相同序号不能通过心跳刷新旧重量。
        self.assertFalse(self.remote.read(session, 1)['fresh'])
        self.now += 5
        self.assertFalse(self.remote.read(session, 1)['usable'])
        self.assertEqual(self.remote.ports(), [])
        self.poll(session, {**data, 'sequence': 2})
        self.assertFalse(self.remote.read(session, 1)['usable'])  # 恢复后的首个长周期仍拒绝采用。
        self.poll(session, {**data, 'sequence': 3})
        self.assertTrue(self.remote.read(session, 1)['usable'])
        with self.assertRaises(HTTPException):
            self.remote.disconnect(session, 2)
        second = self.remote.connect(BalanceConnect(port='COM3'), 1)
        self.remote.disconnect(session, 1)
        self.assertEqual(self.poll()['session_id'], second['connection_id'])
        self.poll(session, {**data, 'sequence': 100, 'weight_g': 999})
        self.assertFalse(self.remote.read(second['connection_id'], 1)['usable'])
        self.now += 16
        self.assertIsNone(self.poll()['session_id'])

    def test_network_delay_is_included_in_reading_age(self):
        self.poll()
        session = self.remote.connect(BalanceConnect(port='COM3'), 1)['connection_id']
        data = dict(connected=True, sequence=1, weight_g=1000, stable=True, fresh=True, usable=True, kind='gross', age_seconds=0)
        self.ack = None  # 未完成往返握手，不能信任设备单方面声称的新鲜度。
        self.poll(session, data)
        self.assertFalse(self.remote.read(session, 1)['usable'])
        self.now += 3
        self.poll(session, {**data, 'sequence': 2})
        delayed = self.remote.read(session, 1)
        self.assertGreaterEqual(delayed['age_seconds'], 3)
        self.assertFalse(delayed['usable'])
        self.now += .5
        self.poll(session, {**data, 'sequence': 3, 'age_seconds': .2})
        self.assertTrue(self.remote.read(session, 1)['usable'])
        self.now += 2
        self.poll(session, {**data, 'sequence': 3})
        self.assertFalse(self.remote.read(session, 1)['fresh'])

    def test_agent_authentication_validation_and_fail_closed(self):
        with patch.object(settings, 'BALANCE_TRANSPORT', 'agent'), patch.object(settings, 'BALANCE_AGENT_TOKEN', 'k' * 40):
            with self.assertRaises(HTTPException):
                require_agent(None)
            with self.assertRaises(HTTPException):
                require_agent(HTTPAuthorizationCredentials(scheme='Bearer', credentials='wrong'))
            with self.assertRaises(HTTPException) as invalid:
                require_agent(HTTPAuthorizationCredentials(scheme='Bearer', credentials='无效设备密钥'))
            self.assertEqual(invalid.exception.status_code, 401)
            require_agent(HTTPAuthorizationCredentials(scheme='Bearer', credentials='k' * 40))
        with patch.object(settings, 'BALANCE_TRANSPORT', 'local'):
            with self.assertRaises(HTTPException):
                require_agent(HTTPAuthorizationCredentials(scheme='Bearer', credentials='k' * 40))
        for weight in (float('nan'), float('inf'), 1000000):
            with self.assertRaises(ValidationError):
                AgentPoll(ports=self.ports, reading={'connected': True, 'sequence': 1, 'weight_g': weight})
        self.poll()
        session = self.remote.connect(BalanceConnect(port='COM3'), 1)['connection_id']
        data = dict(connected=True, sequence=1, weight_g=1000, stable=True, fresh=True, usable=True, kind='net', age_seconds=0)
        self.poll(session, data)
        self.assertFalse(self.remote.read(session, 1)['usable'])
        self.poll(session, {**data, 'sequence': 2, 'weight_g': -1, 'kind': 'gross'})
        self.assertFalse(self.remote.read(session, 1)['usable'])

    def test_local_agent_reuses_handle_and_stops_on_disconnect_or_network_error(self):
        devices = []
        def opener(_config):
            serial = FakeSerial(); devices.append(serial); return serial
        local = BalanceService(opener, lambda: self.ports)
        self.addCleanup(local.stop)
        agent = BalanceAgent('https://example.test', 'k' * 40, service=local, send=lambda body: self.remote.poll(AgentPoll.model_validate(body)))
        agent.step()
        session = self.remote.connect(BalanceConnect(port='COM3'), 1)['connection_id']
        agent.step()
        self.assertEqual(len(devices), 1)
        # 模拟已有串口解析出的稳定读数，测试转发而不等待物理设备。
        local._frame(local.state, b'ST,GW,+1.000kg')
        for _ in range(5):
            agent.step()
        self.assertEqual(self.remote.read(session, 1)['weight_g'], 1000)
        self.assertEqual(len(devices), 1)
        agent.send = lambda _body: (_ for _ in ()).throw(OSError('offline'))
        with self.assertRaises(OSError):
            agent.step()
        self.assertTrue(devices[0].closed)
        self.assertIsNone(agent.local_id)
        agent.send = lambda body: self.remote.poll(AgentPoll.model_validate(body))
        agent.step()
        self.assertEqual(len(devices), 2)
        self.remote.disconnect(session, 1)
        agent.step()
        self.assertTrue(devices[1].closed)
        for address in ('http://example.com', 'https://a:b@example.com', 'https://example.com/path', 'https://'):
            with self.assertRaises(ValueError):
                BalanceAgent(address, 'k' * 40)

    def test_real_http_cloud_and_local_agent(self):
        device = FakeSerial()
        local = BalanceService(lambda _config: device, lambda: self.ports)
        self.addCleanup(local.stop)
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store = BalanceSettingsStore(Path(temp.name) / 'balance.json')
        app = FastAPI()
        app.include_router(balance_api.router, prefix='/api/v1/balance')
        app.include_router(agent_api.router, prefix='/api/v1/balance-agent')
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1, role=UserRole.ADMIN)
        sock = socket.socket(); sock.bind(('127.0.0.1', 0))
        base = f'http://127.0.0.1:{sock.getsockname()[1]}'
        server = uvicorn.Server(uvicorn.Config(app, lifespan='off', log_level='error'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        def cleanup():
            server.should_exit = True; thread.join(timeout=5); sock.close()
        self.addCleanup(cleanup)
        opener = build_opener(ProxyHandler({}))
        def call(method, path, body=None, token=None, expected=200):
            headers = {'Content-Type': 'application/json'}
            if token:
                headers['Authorization'] = 'Bearer ' + token
            request = Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method, headers=headers)
            try:
                response = opener.open(request, timeout=5)
            except HTTPError as exc:
                response = exc
            with response:
                data = json.loads(response.read()); self.assertEqual(response.code, expected, data); return data
        with patch.object(settings, 'BALANCE_TRANSPORT', 'agent'), patch.object(settings, 'BALANCE_AGENT_TOKEN', 'k' * 40), patch.object(agent_api, 'remote_balance_service', self.remote), patch.object(balance_api, 'balance_service', self.remote), patch.object(balance_api, 'balance_settings', store):
            thread.start()
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.02)
            self.assertTrue(server.started)
            call('POST', '/api/v1/balance-agent/poll', {'ports': self.ports}, 'wrong', 401)
            agent = BalanceAgent(base, 'k' * 40, service=local)
            self.addCleanup(agent.stop)
            agent.step()
            self.assertEqual(call('GET', '/api/v1/balance/ports')[0]['port'], 'COM3')
            session = call('POST', '/api/v1/balance/connect')['connection_id']
            agent.step(); local._frame(local.state, b'ST,GW,+2.625kg'); agent.step()
            reading = call('GET', '/api/v1/balance/reading?connection_id=' + session)
            self.assertTrue(reading['usable']); self.assertEqual(reading['weight_g'], 2625)
            call('POST', '/api/v1/balance/disconnect', {'connection_id': session})
            agent.step(); self.assertTrue(device.closed)


if __name__ == '__main__':
    unittest.main()
