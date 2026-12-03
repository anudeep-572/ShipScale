"""Configuration management for the Order Service."""

import os


def _read_secret(env_var: str, file_env_var: str, default: str = "") -> str:
    """Read a sensitive value from a Docker secret file if configured, else from env."""
    secret_path = os.getenv(file_env_var, "").strip()
    if secret_path and os.path.isfile(secret_path):
        with open(secret_path, "r", encoding="utf-8") as handle:
            return handle.read().strip()
    return os.getenv(env_var, default)


class Config:
    """Environment-driven settings for Order Service."""

    SERVICE_NAME = os.getenv("SERVICE_NAME", "order-service")
    SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")

    HOST = os.getenv("ORDER_SERVICE_HOST", "0.0.0.0")
    PORT = int(os.getenv("ORDER_SERVICE_PORT", "5002"))
    DEBUG = os.getenv("ORDER_SERVICE_DEBUG", "false").lower() == "true"
    LOG_LEVEL = os.getenv("ORDER_SERVICE_LOG_LEVEL", "INFO").upper()

    # Inter-service REST API configuration
    PRODUCT_SERVICE_URL = os.getenv("PRODUCT_SERVICE_URL", "http://localhost:5001").rstrip("/")
    REQUEST_TIMEOUT_SECONDS = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "3.0"))

    # Storage backend: "memory" (Phase 1/unit tests) or "mysql" (Phase 2+)
    STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "memory").lower()

    # MySQL configuration (supports Docker Swarm secret files via MYSQL_PASSWORD_FILE)
    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
    MYSQL_USER = os.getenv("MYSQL_USER", "shipscale_user")
    MYSQL_PASSWORD = _read_secret("MYSQL_PASSWORD", "MYSQL_PASSWORD_FILE", "")
    MYSQL_DB = os.getenv("ORDER_DB_NAME", "shipscale_orders")
    MYSQL_CONNECT_TIMEOUT = int(os.getenv("MYSQL_CONNECT_TIMEOUT", "5"))
    MYSQL_AUTO_INIT = os.getenv("MYSQL_AUTO_INIT", "true").lower() == "true"
