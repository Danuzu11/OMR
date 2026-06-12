# Imagen de producción: API OMR (FastAPI + uvicorn). Variable PORT la define el host (p. ej. Render).
FROM python:3.11-slim-bookworm

# Python: sin .pyc, logs en línea, pip sin caché; ONNX solo CPU.
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1
ENV CUDA_VISIBLE_DEVICES=
ENV ORT_USE_CUDA=0

# Sistema: poppler (pdf2image), libgl1 (OpenCV/oemer), resto típico de wheels opencv en slim.
RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencias Python antes del código (mejor capa cache Docker).
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# Código de la API (api/, start_api.py, etc.).
COPY . .

EXPOSE 8000

# Arranque producción: sin reload; puerto desde entorno.
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
