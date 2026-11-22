"""Validation shared by the camera capture endpoints."""
from fastapi import HTTPException


def validate_camera_jpeg(raw: bytes) -> None:
    if not 32 <= len(raw) <= 2 * 1024 * 1024 or not raw.startswith(b'\xff\xd8\xff'):
        raise HTTPException(400, '请使用摄像头拍摄不超过 2 MB 的 JPEG 照片')

    # Read dimensions before decompression, including for small compressed uploads.
    index = 2
    while index + 4 < len(raw) and raw[index] == 255:
        while index < len(raw) and raw[index] == 255:
            index += 1
        if index >= len(raw):
            break
        marker = raw[index]
        index += 1
        if marker in (0xDA, 0xD9):
            break
        length = int.from_bytes(raw[index:index + 2], 'big')
        if length < 2 or index + length > len(raw):
            break
        if marker in (0xC0, 0xC1, 0xC2):
            if length >= 8:
                height = int.from_bytes(raw[index + 3:index + 5], 'big')
                width = int.from_bytes(raw[index + 5:index + 7], 'big')
                if 200 <= width <= 1920 and 200 <= height <= 1920:
                    return
            break
        index += length
    raise HTTPException(400, '照片尺寸无效，请重新使用摄像头拍摄')
