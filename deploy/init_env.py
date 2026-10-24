"""生成新部署所需的随机密钥，不覆盖、不打印真实密码。"""
import argparse
import os
import re
import secrets
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--domain', required=True)
    parser.add_argument('--email', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}', args.domain) or '..' in args.domain:
        parser.error('请填写实际域名，不含协议或路径')
    if not re.fullmatch(r'[^\s=\x00-\x1f]+@[^\s=\x00-\x1f]+\.[A-Za-z]{2,}', args.email):
        parser.error('邮箱格式无效')
    path = Path(__file__).parent / '.env'
    content = (Path(__file__).parent / '.env.example').read_text(encoding='utf-8')
    values = {'DOMAIN': args.domain.lower(), 'ACME_EMAIL': args.email,
              **{key: secrets.token_urlsafe(40) for key in ['DB_PASSWORD', 'MYSQL_ROOT_PASSWORD', 'JWT_SECRET_KEY', 'INIT_ADMIN_PASSWORD', 'BALANCE_AGENT_TOKEN']}}
    for key, value in values.items():
        content = re.sub(rf'^{key}=.*$', f'{key}={value}', content, flags=re.M)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as output:
        output.write(content)
    print('已生成 deploy/.env；请在服务器私下查看初始管理员密码，不要发送到聊天或提交 Git。')


if __name__ == '__main__':
    main()
