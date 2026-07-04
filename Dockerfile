# syntax=docker/dockerfile:1
FROM python:3.10-slim

# ffmpeg is required by moviepy, edge-tts post-processing, and yt-dlp
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install dependencies first to leverage Docker layer caching.
# CPU-only torch keeps the image several GB smaller than the default CUDA build.
COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

# Copy application code (see .dockerignore for exclusions)
COPY . .

# Run as an unprivileged user
RUN useradd --create-home appuser \
    && mkdir -p /app/output \
    && chown -R appuser:appuser /app
USER appuser

ENV PYTHONUNBUFFERED=1 \
    LOG_LEVEL=INFO

EXPOSE 8000

CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]
