"""Configuration management for the ShipScale Swarm Control Plane."""

import os


def _read_secret(env_var: str, file_env_var: str, default: str = "") -> str:
    secret_path = os.getenv(file_env_var, "").strip()
    if secret_path and os.path.isfile(secret_path):
        with open(secret_path, "r", encoding="utf-8") as handle:
            return handle.read().strip()
    return os.getenv(env_var, default)


class Config:
    """Environment-driven settings for Swarm Control Service."""

    SERVICE_NAME = os.getenv("SERVICE_NAME", "control-service")
    SERVICE_VERSION = os.getenv("SERVICE_VERSION", "1.0.0")

    HOST = os.getenv("CONTROL_SERVICE_HOST", "0.0.0.0")
    PORT = int(os.getenv("CONTROL_SERVICE_PORT", "5003"))
    LOG_LEVEL = os.getenv("CONTROL_SERVICE_LOG_LEVEL", "INFO").upper()

    SWARM_STACK_NAME = os.getenv("SWARM_STACK_NAME", "shipscale")
    ALLOWED_SCALE_SERVICES = tuple(
        s.strip()
        for s in os.getenv(
            "ALLOWED_SCALE_SERVICES", "product-service,order-service,frontend"
        ).split(",")
        if s.strip()
    )
    MIN_REPLICAS = int(os.getenv("MIN_REPLICAS", "1"))
    MAX_REPLICAS = int(os.getenv("MAX_REPLICAS", "10"))

    # Authentication token required for mutating scale requests
    CONTROL_API_TOKEN = _read_secret("CONTROL_API_TOKEN", "CONTROL_API_TOKEN_FILE", "")

    # CloudWatch configuration (enabled in Phase 8 on AWS EC2 with IAM role)
    CLOUDWATCH_ENABLED = os.getenv("CLOUDWATCH_ENABLED", "false").lower() == "true"
    AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
    CLOUDWATCH_NAMESPACE = os.getenv("CLOUDWATCH_NAMESPACE", "ShipScale/EC2")
    APP_METRICS_NAMESPACE = os.getenv("APP_METRICS_NAMESPACE", "ShipScale/Application")
    EC2_INSTANCE_ID = os.getenv("EC2_INSTANCE_ID", "").strip()
