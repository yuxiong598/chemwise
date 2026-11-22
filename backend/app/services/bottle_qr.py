"""Decode a single school bottle label from a camera photo."""
import re

from fastapi import HTTPException

from app.services.camera_image import validate_camera_jpeg


def _read_single_qr(detector, image) -> str:
    _, codes, points, _ = detector.detectAndDecodeMulti(image)
    if points is not None and len(points) > 1:
        raise HTTPException(400, '画面中有多个二维码，请对准单瓶标签重拍')
    if codes and codes[0]:
        return codes[0]
    code, _, _ = detector.detectAndDecode(image)
    return code


def decode_school_bottle_qr(photo: bytes) -> str:
    validate_camera_jpeg(photo)
    try:
        import cv2
        import numpy as np
    except (ImportError, OSError):
        raise HTTPException(503, '二维码识别服务暂不可用，请使用扫码枪或手输瓶号') from None

    try:
        image = cv2.imdecode(np.frombuffer(photo, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise HTTPException(400, '照片无法读取，请重拍')

        detector = cv2.QRCodeDetector()
        code = _read_single_qr(detector, image)
        if not code:
            # Some labels decode at a different scale, especially in low-resolution frames.
            longest_edge = max(image.shape)
            scale = min(3, 1440 / longest_edge) if longest_edge <= 960 else 0.75
            scaled = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
            code = _read_single_qr(detector, scaled)
    except (cv2.error, UnicodeDecodeError):
        raise HTTPException(400, '二维码无法读取，请对准单瓶标签重拍') from None

    if not code:
        raise HTTPException(400, '未识别到清晰的二维码，请让标签靠近镜头后重拍')
    if not re.fullmatch(r'[0-9a-fA-F]{24}', code):
        raise HTTPException(400, '请扫描学校标签上的 24 位瓶号二维码')
    return code
