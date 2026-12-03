"""Flask application factory for the ShipScale Swarm Control Plane."""

import logging
from typing import Any

from flask import Flask, jsonify
from flask_cors import CORS

from app.cloudwatch_client import CloudWatchClient
from app.routes import control_bp
from app.swarm_client import SwarmClient
from config import Config


def create_app(
    config_override: dict[str, Any] | None = None,
    swarm_client: SwarmClient | None = None,
    cloudwatch_client: CloudWatchClient | None = None,
) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if config_override:
        app.config.update(config_override)

    logging.basicConfig(
        level=getattr(logging, str(app.config.get("LOG_LEVEL", "INFO")), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    )

    CORS(app)

    client = swarm_client or SwarmClient(
        stack_name=app.config["SWARM_STACK_NAME"],
        allowed_services=app.config["ALLOWED_SCALE_SERVICES"],
        min_replicas=app.config["MIN_REPLICAS"],
        max_replicas=app.config["MAX_REPLICAS"],
    )
    app.extensions["swarm_client"] = client
    app.extensions["cloudwatch_client"] = cloudwatch_client or CloudWatchClient(
        region=app.config["AWS_REGION"],
        ec2_namespace=app.config["CLOUDWATCH_NAMESPACE"],
        app_namespace=app.config["APP_METRICS_NAMESPACE"],
        instance_id=app.config["EC2_INSTANCE_ID"],
    )

    app.register_blueprint(control_bp)

    @app.errorhandler(500)
    def handle_internal_error(err):
        app.logger.exception("Unhandled control-service error: %s", err)
        return jsonify({"error": "Internal Server Error", "message": "Unexpected control plane error."}), 500

    return app
