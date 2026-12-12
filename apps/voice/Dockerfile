# syntax=docker/dockerfile:1
FROM python:3.12.15-slim-trixie@sha256:a6e34c598f2467ed0e9a8d349809fcd8b5c603269512df273a0bb1784edc11b1 AS base
FROM base AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.12.23@sha256:61d393e44e249f2e4b526b6c7ddcecce245946826e608e11c93ad4f5bba55b21 /uv /usr/local/bin/uv
WORKDIR /voice
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-editable

FROM base AS runtime
WORKDIR /voice
RUN groupadd --gid 10001 lootern && useradd --uid 10001 --gid 10001 --no-create-home lootern
ENV PATH="/voice/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 HF_HUB_OFFLINE=1
COPY --from=dependencies /voice/.venv /voice/.venv
COPY agent.py speech.py ./
USER 10001:10001
CMD ["python", "-m", "uvicorn", "speech:app", "--host", "0.0.0.0", "--port", "8091", "--workers", "1"]
