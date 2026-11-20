FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install git for shallow repository cloning and DejaVu fonts for Pygments ImageFormatter
RUN apt-get update \
    && apt-get install -y --no-install-recommends git fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Create non-root runtime user
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid 1000 --create-home --shell /bin/bash appuser

COPY pyproject.toml README.md ./
COPY src ./src
COPY config/runtime_config.example.yaml ./config/runtime_config.example.yaml

RUN pip install --no-cache-dir . \
    && mkdir -p /app/config /app/outputs /app/data/artifacts \
    && chown -R appuser:appuser /app

USER appuser

VOLUME ["/app/config", "/app/outputs", "/app/data"]

EXPOSE 8000

CMD ["adk", "web", "--host", "0.0.0.0", "--port", "8000", "--session_service_uri", "sqlite:////app/data/sessions.db", "--artifact_service_uri", "file:///app/data/artifacts", "/app/src"]
