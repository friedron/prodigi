# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Stage 1: build the Vue frontend
# ---------------------------------------------------------------------------
FROM node:22-slim AS frontend
WORKDIR /build

COPY app/frontend/package.json app/frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

COPY app/frontend/ ./
# Leave empty to have the client connect to the origin it was served from
# (the normal case: server.py serves both the page and Socket.IO).
ARG VITE_BACKEND_URL=
ENV VITE_BACKEND_URL=${VITE_BACKEND_URL}
RUN npm run build

# ---------------------------------------------------------------------------
# Stage 2: Python runtime (Tornado + Socket.IO backend serving the build)
# ---------------------------------------------------------------------------
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLBACKEND=Agg \
    TORNADO_DEBUG=0 \
    PORT=5005 \
    CLIMATE_DATA_DIR=/app/libraries/climate_resilience/processed_climate_data

# ffmpeg:  MP4 export of the MCMC random-walk animation
# libgomp1: OpenMP runtime needed by lightgbm / xgboost wheels
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg libgomp1 \
 && rm -rf /var/lib/apt/lists/*

# torch is a hard dependency of digital-twinning. Install it first from the
# CUDA 12.8 index (needs an NVIDIA driver >= 570 on the host to use the GPU; without
# a GPU torch falls back to the CPU), then pin it so the requirements install below
# cannot swap it out. For an older driver pass e.g.
# --build-arg TORCH_INDEX_URL=https://download.pytorch.org/whl/cu126, for a smaller
# CPU-only image https://download.pytorch.org/whl/cpu.
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cu128
RUN pip install --index-url "${TORCH_INDEX_URL}" torch \
 && pip freeze | grep -i '^torch==' > /tmp/torch-constraint.txt

COPY requirements.txt /tmp/requirements.txt
RUN pip install -c /tmp/torch-constraint.txt -r /tmp/requirements.txt

RUN useradd --create-home --uid 1000 prodigi
WORKDIR /app

COPY --chown=prodigi:prodigi app/server.py ./
COPY --chown=prodigi:prodigi app/handlers ./handlers
COPY --chown=prodigi:prodigi app/utils ./utils
COPY --chown=prodigi:prodigi app/demo ./demo
COPY --from=frontend --chown=prodigi:prodigi /build/dist/ ./static/
# logs/ is written by server.py. The climate data is mounted at runtime:
#   -v /path/to/processed_climate_data:/app/libraries/climate_resilience/processed_climate_data
RUN mkdir -p logs "${CLIMATE_DATA_DIR}" && chown prodigi:prodigi logs "${CLIMATE_DATA_DIR}"

USER prodigi
EXPOSE 5005

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/' % os.environ.get('PORT', '5005'), timeout=4)"

CMD ["sh", "-c", "exec python server.py --port \"${PORT}\""]
