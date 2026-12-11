# StickFrame Studio + Agency, server image (CPU only).
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    STICKFRAME_HOST=0.0.0.0 STICKFRAME_WORKDIR=/work \
    PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core tini \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt pytest==9.2.0
COPY . .
RUN useradd -u 1500 -m sf && mkdir -p /work && chown sf /work
USER sf
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["sh", "/app/deploy/run.sh"]
