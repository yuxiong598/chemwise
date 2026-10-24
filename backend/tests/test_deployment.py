"""部署文件与私密配置生成检查；不能替代 Docker daemon 上的镜像/配置验收。"""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class DeploymentTest(unittest.TestCase):
    def test_environment_generator_does_not_overwrite_or_print_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for name in ('init_env.py', '.env.example'):
                (folder / name).write_bytes((ROOT / 'deploy' / name).read_bytes())
            command = [sys.executable, '-B', str(folder / 'init_env.py'), '--domain', 'chem.example.com', '--email', 'admin@example.com']
            result = subprocess.run(command, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = (folder / '.env').read_text(encoding='utf-8')
            values = dict(line.split('=', 1) for line in saved.splitlines() if line and not line.startswith('#'))
            for key in ('JWT_SECRET_KEY', 'DB_PASSWORD', 'INIT_ADMIN_PASSWORD', 'BALANCE_AGENT_TOKEN'):
                self.assertGreaterEqual(len(values[key]), 32)
                self.assertNotIn(values[key].encode(), result.stdout)
            self.assertNotEqual(values['DB_PASSWORD'], values['MYSQL_ROOT_PASSWORD'])
            again = subprocess.run(command, capture_output=True)
            self.assertNotEqual(again.returncode, 0)
            self.assertEqual((folder / '.env').read_text(encoding='utf-8'), saved)

    def test_deployment_invariants(self):
        compose = (ROOT / 'compose.yaml').read_text(encoding='utf-8')
        self.assertNotIn('3306:3306', compose)
        self.assertNotIn('8000:8000', compose)
        self.assertIn('condition: service_healthy', compose)
        self.assertIn('BALANCE_TRANSPORT: agent', compose)
        nginx = (ROOT / 'deploy/nginx/common.conf').read_text(encoding='utf-8')
        self.assertIn('client_max_body_size 15m', nginx)
        self.assertIn('proxy_pass http://backend:8000;', nginx)
        self.assertNotIn('proxy_pass http://backend:8000/;', nginx)
        self.assertIn('try_files $uri $uri/ /index.html', nginx)
        backend = (ROOT / 'deploy/backend.Dockerfile').read_text(encoding='utf-8')
        self.assertIn('"--workers", "1"', backend)
        self.assertNotIn('--reload', backend)
        for script in ('renew-cert.sh', 'backup.sh'):
            self.assertNotIn(b'\r\n', (ROOT / 'deploy' / script).read_bytes())

    @unittest.skipUnless(importlib.util.find_spec('yaml'), '本机无 PyYAML，只跳过 YAML 解析检查')
    def test_compose_yaml_parse(self):
        import yaml
        config = yaml.safe_load((ROOT / 'compose.yaml').read_text(encoding='utf-8'))
        self.assertEqual(set(config['services']), {'db', 'backend', 'web', 'certbot'})
        self.assertEqual(config['services']['web']['ports'], ['80:80', '443:443'])
        self.assertIn('mysql_data', config['volumes'])
