"""Flask application factory for the Order Service."""

import logging
import socket
import threading
import time
from typing import Any

from flask import Flask, g, jsonify, request
from flask_cors import CORS

from app.mysql_repository import MySQLOrderRepository
from app.product_client import ProductServiceClient
from app.repository import InMemoryOrderRepository
from app.routes import health_bp, orders_bp
from config import Config


class ServiceMetrics:
    """Thread-safe in-process request telemetry for observability."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.total_requests = 0
        self.error_requests = 0
        self.total_latency_ms = 0.0

    def record(self, status_code: int, latency_ms: float) -> None:
        with self._lock:
            self.total_requests += 1
            if status_code >= 400:
                self.error_requests += 1
            self.total_latency_ms += latency_ms

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            avg_ms = (
                round(self.total_latency_ms / self.total_requests, 2)
                if self.total_requests > 0
                else 0.0
            )
            return {
                "total_requests": self.total_requests,
                "error_requests": self.error_requests,
                "avg_response_time_ms": avg_ms,
            }


def create_app(
    config_override: dict[str, Any] | None = None,
    product_client: ProductServiceClient | None = None,
) -> Flask:
    """Create and configure the Order Service Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_override:
        app.config.update(config_override)

    logging.basicConfig(
        level=getattr(logging, str(app.config.get("LOG_LEVEL", "INFO")), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    )

    CORS(app)

    metrics = ServiceMetrics()
    backend = str(app.config.get("STORAGE_BACKEND", "memory")).lower()
    if backend == "mysql":
        repo = MySQLOrderRepository(
            host=app.config["MYSQL_HOST"],
            port=app.config["MYSQL_PORT"],
            user=app.config["MYSQL_USER"],
            password=app.config["MYSQL_PASSWORD"],
            database=app.config["MYSQL_DB"],
            connect_timeout=app.config["MYSQL_CONNECT_TIMEOUT"],
            auto_init=bool(app.config.get("MYSQL_AUTO_INIT", True)),
        )
    else:
        repo = InMemoryOrderRepository()
    client = product_client or ProductServiceClient(
        base_url=app.config["PRODUCT_SERVICE_URL"],
        timeout_seconds=float(app.config["REQUEST_TIMEOUT_SECONDS"]),
    )

    app.extensions["metrics"] = metrics
    app.extensions["order_repo"] = repo
    app.extensions["product_client"] = client

    @app.before_request
    def start_timer() -> None:
        g.request_start_time = time.perf_counter()

    @app.after_request
    def attach_headers_and_record_metrics(response):
        start_time = getattr(g, "request_start_time", None)
        latency_ms = (time.perf_counter() - start_time) * 1000.0 if start_time is not None else 0.0
        metrics.record(response.status_code, latency_ms)

        response.headers["X-Service-Name"] = app.config["SERVICE_NAME"]
        response.headers["X-Service-Instance"] = socket.gethostname()
        response.headers["X-Response-Time-Ms"] = f"{latency_ms:.2f}"
        return response

    app.register_blueprint(health_bp)
    app.register_blueprint(orders_bp)

    @app.errorhandler(404)
    def handle_not_found(_err):
        return jsonify({"error": "Not Found", "message": f"Route {request.path} not found."}), 404

    @app.errorhandler(405)
    def handle_method_not_allowed(_err):
        return jsonify({"error": "Method Not Allowed", "message": f"{request.method} is not allowed on {request.path}."}), 405

    @app.errorhandler(500)
    def handle_internal_error(err):
        app.logger.exception("Unhandled server error: %s", err)
        return jsonify({"error": "Internal Server Error", "message": "An unexpected error occurred."}), 500

    return app
