import asyncio
import json
import unittest

import cv2
import numpy as np
from fastapi import FastAPI

from app.api.deps import authenticated_session
from app.api.v1.endpoints.bottles import router


def qr_image(value: str):
    modules = cv2.QRCodeEncoder_create().encode(value)
    scaled = cv2.resize(modules, None, fx=7, fy=7, interpolation=cv2.INTER_NEAREST)
    return cv2.copyMakeBorder(scaled, 55, 55, 55, 55, cv2.BORDER_CONSTANT, value=255)


class BottleQrTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = FastAPI()
        self.app.include_router(router, prefix='/bottles')
        self.path = '/bottles/decode-qr'

    async def post_photo(self, image):
        _, jpeg = cv2.imencode('.jpg', image)
        sent = []
        consumed = False

        async def receive():
            nonlocal consumed
            if consumed:
                await asyncio.Event().wait()
            consumed = True
            return {'type': 'http.request', 'body': jpeg.tobytes(), 'more_body': False}

        async def send(message):
            sent.append(message)

        await asyncio.wait_for(self.app({
            'type': 'http',
            'asgi': {'version': '3.0', 'spec_version': '2.4'},
            'http_version': '1.1',
            'method': 'POST',
            'scheme': 'http',
            'path': self.path,
            'raw_path': self.path.encode(),
            'headers': [(b'content-type', b'image/jpeg')],
            'query_string': b'',
            'server': ('test', 80),
            'client': ('test', 1),
        }, receive, send), timeout=5)
        return sent[0]['status'], json.loads(sent[1]['body'])

    async def test_decodes_original_school_code_for_authenticated_users(self):
        code = '0123456789abcdef01234567'
        image = qr_image(code)
        status, _ = await self.post_photo(image)
        self.assertEqual(status, 401)
        self.app.dependency_overrides[authenticated_session] = lambda: 1
        self.assertEqual(await self.post_photo(image), (200, {'bottle_no': code}))

    async def test_rejects_missing_wrong_format_and_multiple_codes(self):
        self.app.dependency_overrides[authenticated_session] = lambda: 1
        first = qr_image('0123456789abcdef01234567')
        second = qr_image('abcdef0123456789abcdef01')
        for image, message in (
            (np.full(first.shape, 255, dtype=np.uint8), '未识别'),
            (qr_image('https://example.com/'), '24 位'),
            (cv2.hconcat([first, second]), '多个二维码'),
        ):
            with self.subTest(message=message):
                status, error = await self.post_photo(image)
                self.assertEqual(status, 400)
                self.assertIn(message, error['detail'])
