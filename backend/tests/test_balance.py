"""商家协议与模拟 RS232 串口回归，不打开任何真实 COM 口。"""
import ctypes
import os
import queue
import socket
import threading
import time
import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
from unittest.mock import patch
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import uvicorn
from fastapi import FastAPI, HTTPException
from app.api.deps import get_current_user
from app.api.v1.endpoints import balance as balance_api
from app.schemas.balance import BalanceConnect, BalanceSettings
from app.models.user import UserRole
from app.services.balance_settings import BalanceSettingsStore
from app.services.balance_protocol import parse_weight
from app.services.balance_service import BalanceService


class ProtocolTest(unittest.TestCase):
    def test_vendor_examples_units_and_reverse(self):
        for raw, grams in [('ST,NT,+  2.625kg', '2625'), ('ST,NT+  1.000kg', '1000'),
                           ('ST NT 0002.625kg', '2625'), ('+  2.625 kg', '2625'),
                           ('2.625', '2625'), ('=005.000', '5000'), ('2.625\x1benter.', '2625'),
                           ('G.W.:       4.660kg', '4660')]:
            with self.subTest(raw=raw):
                self.assertEqual(parse_weight(raw).weight_g, Decimal(grams))
        self.assertEqual(parse_weight('=526.200', 'a7_reverse').weight_g, Decimal('2625'))
        self.assertEqual(parse_weight('=000.100', 'a7_reverse').weight_g, Decimal('1000'))
        self.assertEqual(parse_weight('2.625', default_unit='g').weight_g, Decimal('2.625'))
        self.assertEqual(parse_weight('250mg').weight_g, Decimal('.25'))
        self.assertFalse(parse_weight('US,GS,+0.10g').stable)
        self.assertEqual(parse_weight('ST,NT,+1g').kind, 'net')
        self.assertEqual(parse_weight('ST,GW,+1g').kind, 'gross')

    def test_invalid_frames_cannot_be_used_as_weight(self):
        for raw in ['NO.: 00000', 'T.W.: 2.625kg', 'N.W.: 2.035kg', 'U.W.: 1.88g/pcs', 'Total: 1083 pcs']:
            self.assertIsNone(parse_weight(raw))
        for raw in ['abc123', '1.0 1.89 1388', '\x02+001000319\x03', '2.5mL', 'nan', 'OL', '9999999kg']:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_weight(raw)


class FakeSerial:
    def __init__(self):
        self.data = queue.Queue()
        self.commands = []
        self.closed = False
        self.compatibility_used = False

    @property
    def in_waiting(self):
        return 512

    def write(self, command):
        self.commands.append(command)

    def read(self, _size):
        try:
            data = self.data.get(timeout=.05)
            if isinstance(data, Exception):
                raise data
            return data
        except queue.Empty:
            return b''

    def cancel_read(self):
        self.data.put(b'')

    def close(self):
        self.closed = True


class BalanceServiceTest(unittest.TestCase):
    def setUp(self):
        self.devices = []
        self.clock_value = None
        def opener(_config):
            port = FakeSerial(); self.devices.append(port); return port
        self.service = BalanceService(opener, lambda: [{'port': 'COM3', 'description': 'Test balance'}],
                                      lambda: self.clock_value if self.clock_value is not None else time.monotonic())
        self.addCleanup(self.service.stop)

    def wait(self, session, predicate):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            result = self.service.read(session['connection_id'], 1)
            if predicate(result):
                return result
            time.sleep(.02)
        self.fail(f'未取得预期读数：{result}')

    def test_repeated_reads_share_one_handle_and_stable_gross_weight(self):
        session = self.service.connect(BalanceConnect(port='COM3'), 1)
        port = self.devices[-1]
        port.data.put(b'ST,GW,+ 1.000kg\r\n')
        result = self.wait(session, lambda result: result['usable'])
        self.assertEqual(result['weight_g'], 1000)
        port.data.put(b'ST,GW,+ 0.980kg\r\n')
        self.assertEqual(self.wait(session, lambda result: result['sequence'] >= 2)['weight_g'], 980)
        for _ in range(20):
            self.service.read(session['connection_id'], 1)
        self.assertEqual(len(self.devices), 1)
        self.assertEqual(port.commands[0], b'R\r\n')

    def test_net_weight_requires_explicit_no_tare_confirmation(self):
        session = self.service.connect(BalanceConnect(port='COM3'), 1)
        self.devices[-1].data.put(b'ST,NT,+2.625kg\r\n')
        result = self.wait(session, lambda result: result['sequence'] == 1)
        self.assertFalse(result['usable']); self.assertIn('净重', result['error'])
        session = self.service.connect(BalanceConnect(port='COM3', allow_net_as_gross=True), 1)
        self.devices[-1].data.put(b'ST,NT,+2.625kg\r\n')
        self.assertTrue(self.wait(session, lambda result: result['sequence'] == 1)['usable'])

    def test_no_status_requires_three_stable_samples_and_invalid_frames_reset(self):
        session = self.service.connect(BalanceConnect(port='COM3', mode='continuous'), 1)
        self.devices[-1].data.put(b'1.000kg\r1.000kg\r1.000kg\r')
        self.assertTrue(self.wait(session, lambda result: result['sequence'] >= 3)['usable'])
        self.devices[-1].data.put(b'US,GS,+1.050kg\r')
        self.assertFalse(self.wait(session, lambda result: result['sequence'] >= 4)['stable'])
        self.devices[-1].data.put(b'ST,GW,-1g\r')
        self.assertFalse(self.wait(session, lambda result: result['sequence'] >= 5)['usable'])
        self.assertEqual(self.devices[-1].commands, [])

    def test_partial_frames_and_no_newline_reverse_protocol(self):
        session = self.service.connect(BalanceConnect(port='COM3', protocol='a7_reverse'), 1)
        self.devices[-1].data.put(b'=526.')
        self.devices[-1].data.put(b'200=526.200=526.200')
        self.assertEqual(self.wait(session, lambda result: result['usable'])['weight_g'], 2625)

    def test_owner_isolation_old_disconnect_and_unplug(self):
        first = self.service.connect(BalanceConnect(port='COM3'), 1)
        with self.assertRaises(HTTPException) as error:
            self.service.connect(BalanceConnect(port='COM3'), 2)
        self.assertEqual(error.exception.status_code, 409)
        with self.assertRaises(HTTPException):
            self.service.read(first['connection_id'], 2)
        second = self.service.connect(BalanceConnect(port='COM3'), 1)
        self.service.disconnect(first['connection_id'], 1)
        self.assertTrue(self.service.read(second['connection_id'], 1)['connected'])
        self.devices[-1].data.put(OSError('USB removed'))
        self.assertFalse(self.wait(second, lambda result: not result['connected'])['usable'])
        self.assertTrue(self.devices[-1].closed)

    def test_stale_data_and_abandoned_connection_expire(self):
        session = self.service.connect(BalanceConnect(port='COM3'), 1)
        self.devices[-1].data.put(b'ST,GW,1g\r')
        self.wait(session, lambda result: result['usable'])
        self.clock_value = time.monotonic() + 5
        self.assertFalse(self.service.read(session['connection_id'], 1)['fresh'])
        self.clock_value += 20
        time.sleep(.2)
        self.assertFalse(self.service.read(session['connection_id'], 1)['connected'])


class BalanceApiTest(unittest.TestCase):
    def test_authentication_parameters_and_session_isolation(self):
        device = FakeSerial()
        service = BalanceService(lambda _config: device, lambda: [{'port': 'COM3'}])
        self.addCleanup(service.stop)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        store = BalanceSettingsStore(Path(directory.name) / 'balance.json')
        app = FastAPI()
        app.include_router(balance_api.router, prefix='/api/v1/balance')
        # 与现有接口测试一致，使用本地 HTTP，避免引入额外测试依赖。
        sock = socket.socket(); sock.bind(('127.0.0.1', 0))
        server = uvicorn.Server(uvicorn.Config(app, lifespan='off', log_level='error'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
        def cleanup():
            server.should_exit = True; thread.join(timeout=5); sock.close()
        self.addCleanup(cleanup)
        opener = build_opener(ProxyHandler({}))
        def call(method, path, json=None, params=None):
            import json as codec
            from urllib.parse import urlencode
            url = f'http://127.0.0.1:{sock.getsockname()[1]}' + path
            if params:
                url += '?' + urlencode(params)
            request = Request(url, data=codec.dumps(json).encode() if json is not None else None,
                              headers={'Content-Type': 'application/json'}, method=method)
            try:
                response = opener.open(request, timeout=5)
            except HTTPError as error:
                response = error
            with response:
                data = codec.loads(response.read())
                return SimpleNamespace(status_code=response.code, json=lambda: data)
        client = SimpleNamespace(get=lambda path, **kwargs: call('GET', path, **kwargs), post=lambda path, **kwargs: call('POST', path, **kwargs), put=lambda path, **kwargs: call('PUT', path, **kwargs))
        with patch.object(balance_api, 'balance_service', service), patch.object(balance_api, 'list_ports', service.ports), patch.object(balance_api, 'balance_settings', store):
            thread.start()
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.02)
            self.assertTrue(server.started)
            root = '/api/v1/balance'
            self.assertEqual(client.get(root + '/ports').status_code, 401)
            self.assertEqual(client.get(root + '/settings').status_code, 401)
            actor = SimpleNamespace(id=1, role=UserRole.ADMIN)
            app.dependency_overrides[get_current_user] = lambda: actor
            self.assertEqual(client.get(root + '/ports').json(), [{'port': 'COM3'}])
            config = client.get(root + '/settings').json()
            self.assertEqual((config['port'], config['baudrate']), ('COM3', 9600))
            self.assertEqual(client.put(root + '/settings', json={**config, 'baudrate': 12345}).status_code, 422)
            self.assertEqual(client.put(root + '/settings', json={**config, 'port': 'COM99'}).status_code, 200)
            self.assertEqual(client.post(root + '/connect').status_code, 400)
            self.assertEqual(client.put(root + '/settings', json=config).status_code, 200)
            self.assertEqual(BalanceSettingsStore(store.path).get().port, 'COM3')
            # 调用者不能用业务请求覆盖管理员的系统串口配置。
            response = client.post(root + '/connect', json={'port': 'COM99', 'baudrate': 4800})
            self.assertEqual(response.status_code, 200)
            session_id = response.json()['connection_id']
            self.assertTrue(client.get(root + '/reading', params={'connection_id': session_id}).json()['connected'])
            actor.id = 2
            actor.role = UserRole.STUDENT
            self.assertEqual(client.get(root + '/settings').json()['port'], 'COM3')
            self.assertEqual(client.put(root + '/settings', json={**config, 'port': 'COM99'}).status_code, 403)
            self.assertEqual(client.get(root + '/reading', params={'connection_id': session_id}).status_code, 409)
            self.assertEqual(client.post(root + '/disconnect', json={'connection_id': session_id}).status_code, 403)
            actor.id = 1
            actor.role = UserRole.ADMIN
            self.assertEqual(client.post(root + '/disconnect', json={'connection_id': session_id}).status_code, 200)
            self.assertFalse(client.get(root + '/reading', params={'connection_id': session_id}).json()['connected'])
            self.assertEqual(client.put(root + '/settings', json={**config, 'enabled': False}).status_code, 200)
            self.assertEqual(client.post(root + '/connect').status_code, 409)


class BalanceSettingsTest(unittest.TestCase):
    def test_restart_corrupt_file_and_failed_write_preserve_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'balance.json'
            store = BalanceSettingsStore(path)
            self.assertEqual(store.get().baudrate, 9600)
            store.save(BalanceSettings(port='COM8', baudrate=4800))
            self.assertEqual(BalanceSettingsStore(path).get().port, 'COM8')
            with patch.object(Path, 'replace', side_effect=OSError('disk unavailable')):
                with self.assertRaises(HTTPException):
                    store.save(BalanceSettings(port='COM9'))
            self.assertEqual(store.get().port, 'COM8')
            self.assertFalse(path.with_suffix('.json.tmp').exists())
            path.write_text('{invalid', encoding='utf-8')
            with self.assertRaises(HTTPException):
                store.get()
            store.save(BalanceSettings())
            self.assertEqual(store.get().port, 'COM3')


@unittest.skipUnless(os.name == 'nt', 'Windows 专用兼容补丁')
class WindowsCompatibilityTest(unittest.TestCase):
    def test_only_skip_reported_config_failure_after_parameters_verified(self):
        from serial import SerialException, win32
        from serial.serialwin32 import Serial
        from app.services.serial_windows import CompatibleSerial
        port = CompatibleSerial(port=None, baudrate=9600, bytesize=8, parity='N', stopbits=1)
        def state_matches(_handle, pointer):
            state = ctypes.cast(pointer, ctypes.POINTER(win32.DCB)).contents
            state.BaudRate = 9600; state.ByteSize = 8; state.Parity = win32.NOPARITY; state.StopBits = win32.ONESTOPBIT
            return True
        with patch.object(Serial, '_reconfigure_port', side_effect=SerialException('Cannot configure port')), patch.object(win32, 'GetCommState', side_effect=state_matches):
            port._reconfigure_port()
            self.assertTrue(port.compatibility_used)
            port.baudrate = 4800
            with self.assertRaisesRegex(SerialException, '未正确应用'):
                port._reconfigure_port()
        with patch.object(Serial, '_reconfigure_port', side_effect=SerialException('access denied')):
            with self.assertRaisesRegex(SerialException, 'access denied'):
                port._reconfigure_port()


if __name__ == '__main__':
    unittest.main()
