"""从 OpenCV 官方仓库下载固定版本模型并核对 SHA256；不在请求时联网。"""
import hashlib
from urllib.request import urlopen

from app.services.face_engine import MODEL_DIR, MODELS


def main():
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, digest in MODELS.items():
        path = MODEL_DIR / name
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            print(f'{name}: 已就绪', flush=True)
            continue
        category = 'face_detection_yunet' if 'yunet' in name else 'face_recognition_sface'
        url = f'https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/{category}/{name}'
        print(f'下载 {name}', flush=True)
        temporary = path.with_suffix('.onnx.part')
        try:
            with urlopen(url, timeout=60) as response, temporary.open('wb') as output:
                size = 0
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > 40 * 1024 * 1024:
                        raise ValueError('模型文件超过预期大小')
                    output.write(chunk)
            if hashlib.sha256(temporary.read_bytes()).hexdigest() != digest:
                raise ValueError('模型校验失败，请重新下载')
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        print(f'{name}: 校验通过', flush=True)


if __name__ == '__main__':
    main()
