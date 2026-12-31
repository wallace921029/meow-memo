FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache

COPY . .
# A new volume takes over the owner of this directory
RUN useradd --uid 1000 --no-create-home meow && mkdir data && chown meow:meow data
USER meow

EXPOSE 8000
ENTRYPOINT ["sh", "/app/docker-entrypoint.sh"]
# One process only: the queues for parsing, embedding and the Wiki run inside it
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
