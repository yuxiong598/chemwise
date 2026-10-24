"""Windows 采集端：复用串口读取服务，通过 HTTPS 主动连接云端；不启动 Web 服务。"""
import argparse
import json
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler

from app.schemas.balance import BalanceConnect
from app.services.balance_service import BalanceService


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None  # 不能将设备密钥发送给重定向后的其他站点。


class BalanceAgent:
    def __init__(self, base_url, token, service=None, send=None):
        parsed = urlparse(base_url)
        if not parsed.hostname or parsed.path not in ('', '/') or (parsed.scheme != 'https' and not (parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost'))) or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('云端地址必须是 HTTPS，且不能包含账号、密码、查询或片段')
        if len(token) < 32:
            raise ValueError('采集端密钥至少需要 32 个字符')
        self.url = base_url.rstrip('/') + '/api/v1/balance-agent/poll'
        self.token, self.service = token, service or BalanceService()
        self.send = send or self._send
        self.opener = build_opener(ProxyHandler({}), NoRedirect()) if parsed.hostname in ('127.0.0.1', 'localhost') else build_opener(NoRedirect())
        self.cloud_id = self.local_id = None
        self.ack = None
        self.error = ''

    def _send(self, body):
        request = Request(self.url, data=json.dumps(body).encode(), method='POST', headers={
            'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
        with self.opener.open(request, timeout=3) as response:
            data = response.read(65537)
        if len(data) > 65536:
            raise ValueError('云端响应过长')
        return json.loads(data)

    def stop(self):
        self.service.stop()
        self.cloud_id = self.local_id = None
        self.error = ''

    def step(self):
        try:
            reading = self.service.read(self.local_id, 0) if self.local_id else None
            ports = [{'port': item['port'], 'description': str(item.get('description') or '')[:200]} for item in self.service.ports()[:64]]
            body = {'ports': ports, 'ack': self.ack, 'session_id': self.cloud_id,
                    'reading': reading, 'error': self.error}
            command = self.send(body)
            self.ack = command['ack']
        except Exception:
            self.stop()
            raise
        target = command.get('session_id')
        if target == self.cloud_id:
            return
        self.stop()
        self.cloud_id = target
        if target:
            try:
                local = self.service.connect(BalanceConnect.model_validate(command['config']), 0)
                self.local_id = local['connection_id']
            except Exception:
                self.error = '本地串口连接失败，请检查 COM 口、参数及设备占用后重新连接'

    def run(self):
        print('采集端已启动，仅在网页请求称重时打开串口；按 Ctrl+C 退出。', flush=True)
        failed = False
        try:
            while True:
                try:
                    self.step()
                    if failed:
                        print('已恢复与云端的连接', flush=True)
                    failed = False
                except Exception:
                    self.stop()
                    if not failed:
                        print('无法连接云端，已释放串口。请检查 HTTPS 地址、设备密钥和网络。', flush=True)
                    failed = True
                time.sleep(1 if failed else 0.5)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()


def main():
    parser = argparse.ArgumentParser(description='本地天平采集端（HTTPS 出站）')
    parser.add_argument('--config', type=Path, required=True, help='本机私有 JSON 配置文件')
    args = parser.parse_args()
    data = json.loads(args.config.read_text(encoding='utf-8'))
    BalanceAgent(data['server_url'], data['agent_token']).run()


if __name__ == '__main__':
    main()
