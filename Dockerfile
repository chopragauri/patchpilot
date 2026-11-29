FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/
WORKDIR /app
COPY . .
RUN uv sync --frozen --no-dev
EXPOSE 8000
CMD ["uv", "run", "uvicorn", "patchpilot.api.main:app", "--app-dir", "apps/api/src", "--host", "0.0.0.0", "--port", "8000"]
