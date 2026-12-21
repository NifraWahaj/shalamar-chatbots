# The chatbot as one image: the staff pages (shalamar.web), the WhatsApp webhook
# (shalamar.whatsapp) and the tools, run as different
# commands of the same image (compose.yaml).
#
#     docker build -t shalamar-triage .                          production build of the pages
#     docker build --build-arg PAGES_MODE=staging -t ... .       pages marked "staging"
#
# Base images are pinned to exact versions (as uv.lock pins the packages), so a rebuild gives
# the same image. The database, its backups and the logs are not in the image: they live on the
# /data volume, so a new image never touches them.

# ---- 1. the staff pages, built once (Node is only needed here) -------
FROM node:22.20.0-bookworm-slim AS pages
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG PAGES_MODE=production
RUN npx tsc -b && npx vite build --mode "${PAGES_MODE}"

# ---- 2. the Python packages, exactly as locked ------------------------------------------------
FROM python:3.13.7-slim-bookworm AS packages
# uv from PyPI at the version the project uses (no other registry needed to build).
RUN pip install --no-cache-dir uv==0.12.19
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# The locked dependencies first, without the app: this layer is reused until uv.lock changes.
COPY pyproject.toml uv.lock README.md ./
COPY bots/diabetes/pyproject.toml ./bots/diabetes/
RUN uv sync --frozen --no-dev --no-install-workspace
COPY src/ ./src/
COPY bots/diabetes/src/ ./bots/diabetes/src/
# Editable, as in development: the package stays at /app/src, so shalamar.paths.ROOT is /app.
RUN uv sync --frozen --no-dev

# ---- 3. what runs: the app, its rulebook, pictures and settings; no build tools ----------------
FROM python:3.13.7-slim-bookworm
RUN groupadd --system app && useradd --system --gid app --home /app app \
    && mkdir -p /data && chown app:app /data
WORKDIR /app
COPY --from=packages /app/.venv /app/.venv
COPY src/ ./src/
# The diabetes chatbot: its package, the adapter, its voice notes and video (bots/diabetes/SOURCE.md).
COPY bots/diabetes/pyproject.toml ./bots/diabetes/
COPY bots/diabetes/src/ ./bots/diabetes/src/
COPY bots/diabetes/audio/ ./bots/diabetes/audio/
COPY bots/diabetes/media/ ./bots/diabetes/media/
COPY knowledge/ ./knowledge/
COPY media/ ./media/
COPY config/ ./config/
COPY migrations/ ./migrations/
COPY alembic.ini ./
# Only the tools that run on the server. The test tools (e2e_server, fake_whatsapp, the test
# families, the snapshot and API-contract scripts) stay in the source, not in the image.
COPY tools/staff.py tools/maintenance.py tools/whatsapp_doctor.py tools/forget_family.py tools/api_key.py ./tools/
COPY --from=pages /build/frontend/dist ./frontend/dist

# The project folder is /app; everything that changes (database, backups) is on /data.
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    TRIAGE_DB=/data/triage.db \
    BIND_HOST=0.0.0.0 \
    LOG_FORMAT=json

USER app
VOLUME ["/data"]
EXPOSE 8000 8001 8002
CMD ["python", "-m", "shalamar.web"]
