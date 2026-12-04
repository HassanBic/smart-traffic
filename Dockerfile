# Builds the dashboard, then serves dashboard + API from one container.
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git libgl1 libglib2.0-0 libxrender1 libxext6 \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    # EasyOCR downloads its models here; /app/backend/data is a volume, so they survive restarts.
    EASYOCR_MODULE_PATH=/app/backend/data/easyocr
WORKDIR /app/backend
# CPU-only PyTorch first: the default Linux wheel pulls several GB of CUDA libraries
# that are useless without a GPU. requirements.txt then sees torch as already installed.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision
COPY backend/requirements.txt .
RUN pip install -r requirements.txt \
    && (pip install "git+https://github.com/ultralytics/CLIP.git" || true)
COPY backend/ .
COPY --from=web /web/dist /app/frontend/dist
EXPOSE 8000
CMD ["python", "run.py"]
