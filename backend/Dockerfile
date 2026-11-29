FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/app/.cache/huggingface \
    HF_ENDPOINT=https://hf-mirror.com

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch
RUN pip install -r /app/backend/requirements.txt

COPY backend /app/backend
COPY data /app/data
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-small-zh-v1.5')"

WORKDIR /app/backend

EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
