FROM grafana/k6:latest AS k6

FROM python:3.12-slim-bookworm

ARG UV_VERSION=0.12.9
ARG PYTHON_PACKAGE_INDEX=https://pypi.org/simple
RUN python -m pip install --no-cache-dir --index-url "$PYTHON_PACKAGE_INDEX" "uv==$UV_VERSION"

COPY --from=k6 /usr/bin/k6 /usr/local/bin/k6

ENV PYTHONUNBUFFERED=1
WORKDIR /app

COPY . /app
ARG TESTOS_INSTALL_BROWSER=false
ARG UV_CACHE_DIR
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN if [ "$TESTOS_INSTALL_BROWSER" = "true" ]; then \
      apt-get update && apt-get install -y --no-install-recommends libatomic1 && \
      uv sync --locked --all-packages --no-dev --extra web && \
      .venv/bin/python -m playwright install --with-deps chromium --only-shell && \
      rm -rf /var/lib/apt/lists/*; \
    else \
      uv sync --locked --all-packages --no-dev; \
    fi

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000

CMD ["uvicorn", "testos_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
