# Stage 1: 建置「小姐姐狂想曲」React + Vite + TypeScript 前端
FROM node:22-alpine AS frontend-builder
WORKDIR /app/web-react
COPY web-react/package.json ./
RUN npm install
COPY web-react/ ./
RUN npm run typecheck && npm run validate && npm run build

# Stage 2 (target=viewer): 極簡唯讀查詢節點映像（純標準庫，無 Pillow、無爬蟲、無管理程式碼）
FROM python:3.11-slim AS viewer
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EVA_READONLY=true \
    EVA_HOST=0.0.0.0 \
    EVA_PORT=8787 \
    EVA_DB_PATH=/app/data/mv.db \
    EVA_COVER_DIR=/app/data/covers \
    EVA_THUMB_CACHE_DIR=/app/data/thumbs

COPY eva/__init__.py ./eva/
COPY eva/core/__init__.py eva/core/db.py eva/core/logger.py eva/core/normalizer.py eva/core/path_resolver.py eva/core/settings.py ./eva/core/
COPY eva/services/__init__.py eva/services/thumbs.py ./eva/services/
COPY eva/api/__init__.py eva/api/service.py eva/api/server.py ./eva/api/
COPY eva/web/__init__.py eva/web/server.py ./eva/web/
COPY --from=frontend-builder /app/web-react/dist ./web-react/dist

EXPOSE 8787
CMD ["python3", "-m", "eva.web.server", "--readonly", "--host", "0.0.0.0", "--port", "8787"]

# Stage 3 (預設): 完整管理版映像（含 Pillow WebP 縮圖快取、FFmpeg + Intel VAAPI GPU 串流與 CLI 工具）
FROM python:3.11-slim AS runtime
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EVA_HOST=0.0.0.0 \
    EVA_PORT=8787 \
    LIBVA_DRIVER_NAME=iHD

RUN set -eux; \
    if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
      sed -i 's/Components: main$/Components: main contrib non-free non-free-firmware/' /etc/apt/sources.list.d/debian.sources; \
    elif [ -f /etc/apt/sources.list ]; then \
      sed -i 's/ main$/ main contrib non-free non-free-firmware/g' /etc/apt/sources.list; \
    fi; \
    apt-get update; \
    apt-get install -y --no-install-recommends ffmpeg libva-drm2 vainfo; \
    (apt-get install -y --no-install-recommends intel-media-va-driver-non-free || apt-get install -y --no-install-recommends intel-media-va-driver); \
    rm -rf /var/lib/apt/lists/*; \
    pip install --no-cache-dir pillow>=10.4.0

COPY eva/ ./eva/
COPY eva_cli.py start_web.sh ./
COPY --from=frontend-builder /app/web-react/dist ./web-react/dist

RUN chmod +x /app/start_web.sh
EXPOSE 8787

CMD ["python3", "-m", "eva.web.server", "--host", "0.0.0.0", "--port", "8787"]
