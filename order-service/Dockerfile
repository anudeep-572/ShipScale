# syntax=docker/dockerfile:1
FROM python:3.12-slim

LABEL org.opencontainers.image.title="shipscale-order-service" \
      org.opencontainers.image.description="ShipScale Order Orchestration Microservice"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ORDER_SERVICE_HOST=0.0.0.0 \
    ORDER_SERVICE_PORT=5002

WORKDIR /app

# Create unprivileged runtime user
RUN groupadd --system appgroup && useradd --system --gid appgroup appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY config.py wsgi.py ./
COPY app ./app

RUN chown -R appuser:appgroup /app
USER appuser

EXPOSE 5002

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:5002/health', timeout=3).status == 200 else 1)"

CMD ["gunicorn", "--bind", "0.0.0.0:5002", "--workers", "2", "--threads", "4", "--timeout", "30", "--access-logfile", "-", "--error-logfile", "-", "wsgi:app"]
