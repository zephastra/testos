FROM grafana/k6:latest AS k6

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

COPY --from=k6 /usr/bin/k6 /usr/local/bin/k6

ENV PYTHONUNBUFFERED=1
WORKDIR /app

COPY . /app
ARG TESTOS_INSTALL_BROWSER=false
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/playwright
RUN if [ "$TESTOS_INSTALL_BROWSER" = "true" ]; then \
      uv sync --locked --all-packages --no-dev --extra web && \
      .venv/bin/python -m playwright install --with-deps chromium --only-shell; \
    else \
      uv sync --locked --all-packages --no-dev; \
    fi

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000

CMD ["uvicorn", "testos_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
