"""CPU 上的 YuNet + SFace；完整单人脸检测、对齐、特征归一化。"""
import base64
import binascii
import hashlib
import math
import os
import threading
from pathlib import Path

from fastapi import HTTPException

MODEL_DIR = Path(__file__).resolve().parents[2] / 'face_models'
os.environ.setdefault('OPENCV_IO_MAX_IMAGE_PIXELS', '3686400')
MODELS = {
    'face_detection_yunet_2023mar.onnx': '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4',
    'face_recognition_sface_2021dec.onnx': '0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79',
}


def decode_photo(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise HTTPException(400, '照片编码无效，请重新拍摄') from None
    if not 32 <= len(raw) <= 2 * 1024 * 1024 or not raw.startswith(b'\xff\xd8\xff'):
        raise HTTPException(400, '请使用摄像头拍摄不超过 2 MB 的 JPEG 照片')
    # 解码前检查 JPEG 尺寸，防止压缩小文件携带过大图像。
    index, size = 2, None
    while index + 4 < len(raw):
        if raw[index] != 255:
            break
        while index < len(raw) and raw[index] == 255:
            index += 1
        if index >= len(raw):
            break
        marker = raw[index]; index += 1
        if marker in (0xDA, 0xD9):
            break
        length = int.from_bytes(raw[index:index + 2], 'big')
        if length < 2 or index + length > len(raw):
            break
        if marker in (0xC0, 0xC1, 0xC2):
            size = (int.from_bytes(raw[index + 5:index + 7], 'big'), int.from_bytes(raw[index + 3:index + 5], 'big'))
            break
        index += length
    if not size or not all(200 <= value <= 1920 for value in size):
        raise HTTPException(400, '照片尺寸无效，请重新使用摄像头拍摄')
    return raw


def normalize(feature):
    if len(feature) != 128 or not all(math.isfinite(float(v)) for v in feature):
        raise HTTPException(400, '人脸特征无效，请重拍')
    norm = math.sqrt(sum(float(v) ** 2 for v in feature))
    if norm < 1e-8:
        raise HTTPException(400, '人脸特征无效，请重拍')
    return [float(v) / norm for v in feature]


def similarity(first, second):
    return sum(a * b for a, b in zip(first, second, strict=True))


class FaceEngine:
    def __init__(self):
        self.lock = threading.Lock()
        self.detector = self.recognizer = None

    def _load(self):
        if self.detector is not None:
            return
        try:
            import cv2
            import numpy
            for name, digest in MODELS.items():
                if hashlib.sha256((MODEL_DIR / name).read_bytes()).hexdigest() != digest:
                    raise ValueError('model checksum')
            cv2.setNumThreads(1)
            detector = cv2.FaceDetectorYN.create(str(MODEL_DIR / next(iter(MODELS))), '', (640, 480), 0.9, 0.3, 5000)
            recognizer = cv2.FaceRecognizerSF.create(str(MODEL_DIR / 'face_recognition_sface_2021dec.onnx'), '')
            self.cv, self.np, self.detector, self.recognizer = cv2, numpy, detector, recognizer
        except (ImportError, OSError, ValueError):
            raise HTTPException(503, '人脸模型或依赖尚未就绪，请管理员执行人脸模型安装命令') from None

    def feature(self, encoded):
        raw = decode_photo(encoded)
        if not self.lock.acquire(blocking=False):
            raise HTTPException(429, '人脸识别正在处理其他请求，请稍后重试', headers={'Retry-After': '2'})
        try:
            self._load()
            cv, np = self.cv, self.np
            image = cv.imdecode(np.frombuffer(raw, np.uint8), cv.IMREAD_COLOR)
            if image is None:
                raise HTTPException(400, '照片无法解码，请重拍')
            scale = min(1, 640 / max(image.shape[:2]))
            image = cv.resize(image, (round(image.shape[1] * scale), round(image.shape[0] * scale)))
            self.detector.setInputSize((image.shape[1], image.shape[0]))
            _, faces = self.detector.detect(image)
            if faces is None or len(faces) == 0:
                raise HTTPException(400, '没有检测到清晰人脸，请正对摄像头重拍')
            if len(faces) != 1:
                raise HTTPException(400, '画面中只能有一人，请其他人离开画面后重拍')
            face = faces[0]
            x, y, width, height = face[:4]
            if min(width, height) < 80 or x < 0 or y < 0 or x + width > image.shape[1] or y + height > image.shape[0]:
                raise HTTPException(400, '请靠近摄像头，并让整张脸保持在画面内')
            aligned = self.recognizer.alignCrop(image, face)
            gray = cv.cvtColor(aligned, cv.COLOR_BGR2GRAY)
            if not 35 <= float(gray.mean()) <= 220 or cv.Laplacian(gray, cv.CV_64F).var() < 25:
                raise HTTPException(400, '光线不足、过亮或画面模糊，请调整后重拍')
            return normalize(self.recognizer.feature(aligned).reshape(-1).tolist())
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, '人脸识别运行失败，请重试或联系管理员检查模型') from None
        finally:
            self.lock.release()


face_engine = FaceEngine()
