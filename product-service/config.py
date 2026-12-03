"""Configuration management for the Product Service."""

import os


def _read_secret(env_var: str, file_env_var: str, default: str = "") -> str:
    """Read a sensitive value from a Docker secret file if configured, else from env."""
    secret_path = os.getenv(file_env_var, "").strip()
    if secret_path and os.path.isfile(secret_path):
        with open(secret_path, "r", encoding="utf-8") as handle:
            return handle.read().strip()
    return os.getenv(env_var, default)


class Config:
    """Environment-driven settings for Product Service."""

    SERVICE_NAME = os.getenv("SERVICE_NAME", "product-service")
    SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")

    HOST = os.getenv("PRODUCT_SERVICE_HOST", "0.0.0.0")
    PORT = int(os.getenv("PRODUCT_SERVICE_PORT", "5001"))
    DEBUG = os.getenv("PRODUCT_SERVICE_DEBUG", "false").lower() == "true"
    LOG_LEVEL = os.getenv("PRODUCT_SERVICE_LOG_LEVEL", "INFO").upper()

    # Storage backend: "memory" (Phase 1/unit tests) or "mysql" (Phase 2+)
    STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "memory").lower()
    SEED_SAMPLE_DATA = os.getenv("PRODUCT_SERVICE_SEED_DATA", "false").lower() == "true"

    # MySQL configuration (supports Docker Swarm secret files via MYSQL_PASSWORD_FILE)
    MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
    MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
    MYSQL_USER = os.getenv("MYSQL_USER", "shipscale_user")
    MYSQL_PASSWORD = _read_secret("MYSQL_PASSWORD", "MYSQL_PASSWORD_FILE", "")
    MYSQL_DB = os.getenv("PRODUCT_DB_NAME", "shipscale_products")
    MYSQL_CONNECT_TIMEOUT = int(os.getenv("MYSQL_CONNECT_TIMEOUT", "5"))
    MYSQL_AUTO_INIT = os.getenv("MYSQL_AUTO_INIT", "true").lower() == "true"
