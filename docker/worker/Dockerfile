# Celery worker image
FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        git \
        gcc \
        libffi-dev \
        # Docker CLI so the worker can spin up sandbox containers
        docker.io \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml .
RUN pip install --no-cache-dir -e "."

COPY litelord/ ./litelord/

# Worker runs as non-root but needs docker socket access
RUN useradd --create-home worker && usermod -aG docker worker
USER worker

CMD ["celery", "-A", "litelord.worker.celery_app", "worker", \
     "--loglevel=info", "--concurrency=2"]
