FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1
COPY sdk/ /sdk/
COPY worker/pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --no-install-project
COPY worker/ .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync
CMD ["uv", "run", "python", "-m", "worker.main"]
