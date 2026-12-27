# Multi-stage Dockerfile for RackScan («СтойкаСкан») — single-origin Railway deploy
# Stage 1: build React + Vite frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: compact CPU-only Python runtime serving both FastAPI API & frontend/dist
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    RACKSCAN_ENABLE_HYBRID=1 \
    RACKSCAN_ENABLE_WBF=0 \
    RACKSCAN_AGNOSTIC_NMS=1 \
    RACKSCAN_IMGSZ=960 \
    RACKSCAN_NMS_IOU=0.45 \
    PORT=8000

# System deps required by opencv-python-headless / ultralytics
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 libgomp1 libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install CPU-only PyTorch first to keep the Railway image small and RAM-friendly
RUN pip install --no-cache-dir \
    --index-url https://download.pytorch.org/whl/cpu \
    torch torchvision

COPY backend/requirements-prod.txt /app/backend/requirements-prod.txt
RUN pip install --no-cache-dir -r /app/backend/requirements-prod.txt

# Copy backend code, built frontend, and production weights only
COPY backend/ /app/backend/
COPY --from=frontend-builder /src/frontend/dist /app/frontend/dist
COPY ml/weights/best.pt /app/ml/weights/best.pt
COPY ml/weights/aux_recall.pt /app/ml/weights/aux_recall.pt

WORKDIR /app/backend
EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
