# ----- Stage 1: build -----
FROM python:3.12-slim AS builder

WORKDIR /build

COPY pyproject.toml ./
COPY insightpulse/ ./insightpulse/

RUN pip install --no-cache-dir --upgrade build \
    && python -m build --wheel --outdir /dist

# ----- Stage 2: runtime -----
FROM python:3.12-slim AS runtime

# Non-root user for the app
RUN groupadd --system insightpulse \
    && useradd --system --gid insightpulse --create-home --shell /bin/bash insightpulse

WORKDIR /app

# Install the built wheel + runtime deps only (no build tools)
COPY --from=builder /dist/*.whl /tmp/
RUN pip install --no-cache-dir /tmp/*.whl \
    && rm -rf /tmp/*.whl

# State DB lives in /data by default; mount a volume there
RUN mkdir -p /data && chown -R insightpulse:insightpulse /data
ENV INSIGHTPULSE_STATE_PATH=/data/state.db

USER insightpulse

EXPOSE 8000

# Default to the API server; override with `insightpulse ...` to run CLI commands
CMD ["uvicorn", "insightpulse.api:app", "--host", "0.0.0.0", "--port", "8000"]
