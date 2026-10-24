"""云端单台天平的中转状态；采集端仅主动出站，不开放本地端口。"""
import threading
import time
from uuid import uuid4

from fastapi import HTTPException


class RemoteBalanceService:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.state = None
        self.agent_seen = None
        self.agent_ports = []
        self.agent_error = ''
        self.poll_times = {}

    def _online(self):
        return self.agent_seen is not None and self.clock() - self.agent_seen <= 4

    def _expire(self):
        if self.state and self.clock() - self.state['heartbeat'] > 15:
            self.state['active'] = False

    def ports(self):
        with self.lock:
            return list(self.agent_ports) if self._online() else []

    def connect(self, config, owner_id):
        with self.lock:
            self._expire()
            if not self._online():
                raise HTTPException(503, '本地天平采集程序未在线，请在连接天平的电脑上启动采集端')
            if self.state and self.state['active'] and self.state['owner'] != owner_id:
                raise HTTPException(409, '天平正被其他操作占用，请稍后再连接')
            if config.port not in [item['port'] for item in self.agent_ports]:
                raise HTTPException(400, '采集电脑上未找到所选串口，请在天平设置中刷新并核对')
            self.state = {'id': str(uuid4()), 'owner': owner_id, 'config': config,
                          'active': True, 'heartbeat': self.clock(), 'reading': None,
                          'received': None, 'sequence': -1}
            return self._snapshot()

    def _snapshot(self):
        state = self.state
        data = dict(state['reading'] or {})
        age = self.clock() - state['received'] if state['received'] is not None else None
        connected = bool(state['active'] and self._online() and data.get('connected'))
        error = data.get('error', '')
        if not self._online():
            error = '本地天平采集端已离线，请检查采集电脑和网络'
        elif self.agent_error:
            error = self.agent_error
        elif state['reading'] is None:
            error = '等待本地采集端连接天平'
        elif not state['active']:
            error = '称重会话已关闭，请重新连接'
        fresh = age is not None and age <= 2 and bool(data.get('fresh'))
        weight = data.get('weight_g')
        allowed_kind = data.get('kind') != 'net' or state['config'].allow_net_as_gross
        usable = bool(connected and fresh and data.get('stable') and data.get('usable') and not error
                      and weight is not None and weight >= 0 and allowed_kind)
        return {'connection_id': state['id'], 'connected': connected or (state['reading'] is None and state['active'] and self._online()),
                'sequence': max(state['sequence'], 0), 'weight_g': weight, 'stable': bool(data.get('stable')),
                'fresh': fresh, 'usable': usable, 'kind': data.get('kind', 'unknown'),
                'raw_line': data.get('raw_line', ''), 'error': error, 'age_seconds': age,
                'compatibility_used': bool(data.get('compatibility_used'))}

    def read(self, connection_id, owner_id):
        with self.lock:
            self._expire()
            if not self.state or self.state['id'] != str(connection_id) or self.state['owner'] != owner_id:
                raise HTTPException(409, '天平会话已失效，请重新连接')
            self.state['heartbeat'] = self.clock()
            return self._snapshot()

    def disconnect(self, connection_id, owner_id):
        with self.lock:
            if not self.state or self.state['id'] != str(connection_id):
                return
            if self.state['owner'] != owner_id:
                raise HTTPException(403, '不能断开其他操作的天平连接')
            self.state['active'] = False

    def poll(self, body):
        with self.lock:
            now = self.clock()
            # 上次响应到本次请求的完整周期，是网络传输耗时的保守上界。
            # 使用云端单调时钟，无需依赖 Windows 与服务器校时。
            issued = self.poll_times.get(str(body.ack))
            transport_age = now - issued if issued is not None else None
            ack = str(uuid4())
            self.poll_times[ack] = now
            if len(self.poll_times) > 8:
                self.poll_times.pop(next(iter(self.poll_times)))
            self.agent_seen = now
            self.agent_ports = [item.model_dump() for item in body.ports]
            self.agent_error = body.error
            self._expire()
            state = self.state
            if not state or not state['active']:
                return {'ack': ack, 'session_id': None, 'config': None}
            if str(body.session_id) == state['id'] and body.reading is not None:
                reading = body.reading.model_dump()
                # 同一序号的重复上报不能延长重量有效期。
                if reading['sequence'] != state['sequence']:
                    state['sequence'] = reading['sequence']
                    state['received'] = now - reading['age_seconds'] - transport_age if reading['age_seconds'] is not None and transport_age is not None else None
                state['reading'] = reading
            return {'ack': ack, 'session_id': state['id'], 'config': state['config'].model_dump()}

    def stop(self):
        with self.lock:
            if self.state:
                self.state['active'] = False


remote_balance_service = RemoteBalanceService()
