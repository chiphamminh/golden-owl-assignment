FROM python:3.10-slim

# System dependencies: Tesseract OCR for CPU-friendly scanned PDF/image baseline
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install Python dependencies first for better layer caching
COPY requirements.txt .
RUN pip install -r requirements.txt

# Copy project code, schema, labels, pre-built eval artifacts, and docs
# Note: Ollama and multi-GB model weights are NOT bundled in this image.
# Point OLLAMA_BASE_URL to the host Ollama server (e.g., http://host.docker.internal:11434).
COPY . .

CMD ["python", "run.py", "--help"]
