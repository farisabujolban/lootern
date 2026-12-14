# syntax=docker/dockerfile:1
FROM node:22.23.4-bookworm-slim@sha256:de170b39439eb0e5a3444ad7d60b015614a381e10fecae2e30ec9e735122f38d AS web-build
WORKDIR /app
RUN npm install --global pnpm@11.28.7
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/package.json
COPY apps/api/package.json apps/api/package.json
RUN pnpm install --frozen-lockfile
COPY apps/web/ apps/web/
COPY docs/notices/editor-dependencies.txt docs/notices/editor-dependencies.txt
ARG VITE_LOOTERN_SHOW_RESET_CHAT_BUTTON=false
RUN pnpm --filter @lootern/web build

FROM python:3.12.15-slim-trixie@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1 AS python-base

FROM python-base AS python-build
COPY --from=ghcr.io/astral-sh/uv:0.12.23@sha256:61d393e44e249f2e4b526b6c7ddcecce245946826e608e11c93ad4f5bba55b21 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
ARG INSTALL_DOCUMENTS=false
RUN if [ "$INSTALL_DOCUMENTS" = true ]; then uv sync --locked --no-dev --no-install-project --extra documents; else uv sync --locked --no-dev --no-install-project; fi

FROM python-base AS runtime
WORKDIR /app
ARG INSTALL_DOCUMENTS=false
# Debian security updates determine the OCR package version at image build time.
# hadolint ignore=DL3008
RUN if [ "$INSTALL_DOCUMENTS" = true ]; then apt-get update && apt-get install --no-install-recommends -y tesseract-ocr && rm -rf /var/lib/apt/lists/*; fi
RUN groupadd --gid 10001 lootern && useradd --uid 10001 --gid 10001 --no-create-home lootern && mkdir -p /app/model-cache /app/data/documents && chown 10001:10001 /app/model-cache /app/data/documents
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 LOOTERN_REQUIRE_WEB_BUILD=1
COPY --from=python-build /app/.venv /app/.venv
COPY apps/api/app/ apps/api/app/
COPY --from=web-build /app/apps/web/dist/ apps/web/dist/
COPY docs/notices/ /usr/share/licenses/lootern/
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "apps/api", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--forwarded-allow-ips", ""]
