# =============================================================================
# backend/Dockerfile  — ATVDS FastAPI / Celery backend
#
# Multi-stage build:
#   builder  — installs Python dependencies via pip (no dev tools in final image)
#   runtime  — minimal CUDA + Python runtime, non-root user
#
# Base image: nvidia/cuda 12.4 devel (builder) → runtime (final)
# Python: 3.11 (matches pyproject.toml)
# =============================================================================

# ---------------------------------------------------------------------------
# Stage 1: builder
# Install all Python packages into a dedicated prefix so we can copy them
# cleanly into the runtime stage without bringing build-time tooling.
# ---------------------------------------------------------------------------
FROM nvidia/cuda:12.4.1-cudnn-devel-ubuntu22.04 AS builder

# Prevent interactive prompts from apt
ENV DEBIAN_FRONTEND=noninteractive

# System dependencies needed at build time (compilers, headers for native exts)
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.11 \
        python3.11-dev \
        python3.11-venv \
        python3-pip \
        build-essential \
        libpq-dev \
        libgl1-mesa-glx \
        libglib2.0-0 \
        libsm6 \
        libxrender1 \
        libxext6 \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Make python3.11 the default python3
RUN update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 \
    && update-alternatives --install /usr/bin/python  python  /usr/bin/python3.11 1

# Create an isolated virtual-env for clean copy into runtime stage
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Upgrade pip / setuptools
RUN pip install --no-cache-dir --upgrade pip setuptools wheel

# Copy only dependency manifests first (better layer caching)
WORKDIR /build
COPY pyproject.toml poetry.lock* ./

# Install poetry and export requirements, then install without extras
# (falls back to pip install . if no lock file exists)
RUN pip install --no-cache-dir poetry==1.8.3 \
    && poetry config virtualenvs.create false \
    && poetry install --only main --no-root --no-interaction --no-ansi \
    || pip install --no-cache-dir -e .

# ---------------------------------------------------------------------------
# Stage 2: runtime
# Lean CUDA runtime image — no compilers, no dev headers.
# ---------------------------------------------------------------------------
FROM nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04 AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    # Ensure CUDA libs are found by PyTorch / ultralytics
    LD_LIBRARY_PATH="/usr/local/cuda/lib64:${LD_LIBRARY_PATH}"

# Minimal runtime OS packages
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.11 \
        python3.11-venv \
        libpq5 \
        libgl1-mesa-glx \
        libglib2.0-0 \
        libsm6 \
        libxrender1 \
        libxext6 \
        curl \
    && update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1 \
    && update-alternatives --install /usr/bin/python  python  /usr/bin/python3.11 1 \
    && rm -rf /var/lib/apt/lists/*

# Copy the pre-built virtual-env from builder
COPY --from=builder /opt/venv /opt/venv

# ---------------------------------------------------------------------------
# Non-root user
# ---------------------------------------------------------------------------
RUN groupadd --gid 1001 appgroup \
    && useradd --uid 1001 --gid appgroup --shell /bin/bash --create-home appuser

# ---------------------------------------------------------------------------
# Application code
# ---------------------------------------------------------------------------
WORKDIR /app

# Copy application source (respect .dockerignore for speed)
COPY --chown=appuser:appgroup . /app

# Shared model volume mount point — owner must be appuser so the worker
# process can write downloaded model weights on first run
RUN mkdir -p /app/models && chown appuser:appgroup /app/models

# Switch to non-root for all subsequent RUN / CMD / ENTRYPOINT
USER appuser

# Expose the FastAPI port (Uvicorn)
EXPOSE 8000

# Default command — overridden per-service in docker-compose.yml
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
