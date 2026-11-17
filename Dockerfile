# Build from the FYP/ project root (the build needs Backend/ and Model Training/):
#   docker build -t fyp-backend .
#   docker compose up --build
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first so code changes reuse the cached layer.
COPY Backend/requirements.txt Backend/requirements.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install -r Backend/requirements.txt

# App code + trained ML artifacts. app/core/config.py resolves the project root
# as /app, so the model must stay at /app/Model Training/.
COPY Backend/ Backend/
COPY "Model Training/" "Model Training/"

RUN useradd --create-home --uid 1000 fyp \
    && chmod +x Backend/docker-entrypoint.sh \
    && chown -R fyp:fyp /app
USER fyp

WORKDIR /app/Backend
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

ENTRYPOINT ["./docker-entrypoint.sh"]
