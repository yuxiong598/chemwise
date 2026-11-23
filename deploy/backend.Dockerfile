FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 tzdata \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/face_models/README.md backend/face_models/SFACE_LICENSE backend/face_models/YUNET_LICENSE ./face_models/
RUN test -s /app/app/data/hazard_catalog.json \
    && python -m app.utils.download_face_models
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/uploads/ocr /app/data \
    && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
# 队列、天平会话和限流均为单进程；不要增加 workers 或 backend 副本。
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
