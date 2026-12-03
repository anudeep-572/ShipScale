"""HTTP routes for the ShipScale Swarm Control Plane."""

from datetime import datetime, timezone
import hmac
import socket

from flask import Blueprint, current_app, jsonify, request

from app.cloudwatch_client import CloudWatchUnavailableError
from app.swarm_client import (
    ServiceNotAllowedError,
    SwarmServiceNotFoundError,
    SwarmUnavailableError,
)

control_bp = Blueprint("control", __name__)


def _require_control_token():
    configured = current_app.config.get("CONTROL_API_TOKEN", "")
    if not configured:
        return (
            jsonify(
                {
                    "error": "Service Unavailable",
                    "message": "CONTROL_API_TOKEN is not configured on the control plane.",
                }
            ),
            503,
        )

    provided = request.headers.get("X-Control-Token", "")
    if not provided or not hmac.compare_digest(provided, configured):
        return (
            jsonify(
                {
                    "error": "Unauthorized",
                    "message": "Valid X-Control-Token header is required for scaling.",
                }
            ),
            401,
        )
    return None


@control_bp.route("/health", methods=["GET"])
def health():
    swarm_client = current_app.extensions["swarm_client"]
    active = swarm_client.is_swarm_active()
    return jsonify(
        {
            "status": "healthy" if active else "degraded",
            "service": current_app.config["SERVICE_NAME"],
            "version": current_app.config["SERVICE_VERSION"],
            "instance_id": socket.gethostname(),
            "swarm_active": active,
            "cloudwatch_configured": bool(current_app.config.get("CLOUDWATCH_ENABLED")),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )


@control_bp.route("/api/control/nodes", methods=["GET"])
def list_nodes():
    swarm_client = current_app.extensions["swarm_client"]
    try:
        nodes = swarm_client.list_nodes()
    except SwarmUnavailableError as exc:
        return jsonify({"error": "Service Unavailable", "message": str(exc)}), 503

    return jsonify({"nodes": nodes, "count": len(nodes)})


@control_bp.route("/api/control/services", methods=["GET"])
def list_services():
    swarm_client = current_app.extensions["swarm_client"]
    try:
        services = swarm_client.list_services()
    except SwarmUnavailableError as exc:
        return jsonify({"error": "Service Unavailable", "message": str(exc)}), 503

    return jsonify({"services": services, "count": len(services)})


@control_bp.route("/api/control/scale", methods=["POST"])
def scale_service():
    auth_error = _require_control_token()
    if auth_error is not None:
        return auth_error

    if not request.is_json:
        return jsonify({"error": "Validation Error", "message": "Content-Type must be application/json."}), 400
    payload = request.get_json(silent=True) or {}

    service = payload.get("service")
    replicas = payload.get("replicas")
    if not isinstance(service, str) or not service.strip():
        return jsonify({"error": "Validation Error", "message": "service name is required."}), 400

    swarm_client = current_app.extensions["swarm_client"]
    try:
        result = swarm_client.scale_service(service, replicas)
    except ValueError as exc:
        return jsonify({"error": "Validation Error", "message": str(exc)}), 400
    except ServiceNotAllowedError as exc:
        return jsonify({"error": "Forbidden", "message": str(exc)}), 403
    except SwarmServiceNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404
    except SwarmUnavailableError as exc:
        return jsonify({"error": "Service Unavailable", "message": str(exc)}), 503

    return jsonify({"message": "Service scaled successfully.", **result})


@control_bp.route("/api/control/monitoring", methods=["GET"])
def monitoring():
    if not current_app.config.get("CLOUDWATCH_ENABLED"):
        return (
            jsonify(
                {
                    "error": "Not Configured",
                    "message": "Amazon CloudWatch integration is not configured yet (Phase 8).",
                    "configured": False,
                }
            ),
            503,
        )

    cw_client = current_app.extensions["cloudwatch_client"]
    try:
        data = cw_client.fetch_instance_metrics()
    except CloudWatchUnavailableError as exc:
        return jsonify({"error": "Service Unavailable", "message": str(exc), "configured": False}), 503

    return jsonify(data)


@control_bp.route("/api/control/monitoring/publish", methods=["POST"])
def publish_monitoring():
    auth_error = _require_control_token()
    if auth_error is not None:
        return auth_error

    if not current_app.config.get("CLOUDWATCH_ENABLED"):
        return jsonify({"error": "Not Configured", "message": "CLOUDWATCH_ENABLED is false."}), 503

    if not request.is_json:
        return jsonify({"error": "Validation Error", "message": "Content-Type must be application/json."}), 400
    payload = request.get_json(silent=True) or {}

    try:
        healthy_services = int(payload["healthy_services"])
        avg_latency_ms = float(payload["avg_latency_ms"])
        error_count = int(payload["error_count"])
    except (KeyError, TypeError, ValueError):
        return (
            jsonify(
                {
                    "error": "Validation Error",
                    "message": "Provide numeric healthy_services, avg_latency_ms, and error_count.",
                }
            ),
            400,
        )

    cw_client = current_app.extensions["cloudwatch_client"]
    try:
        cw_client.publish_application_metrics(
            healthy_services=healthy_services,
            avg_latency_ms=avg_latency_ms,
            error_count=error_count,
            stack_name=current_app.config["SWARM_STACK_NAME"],
        )
    except CloudWatchUnavailableError as exc:
        return jsonify({"error": "Service Unavailable", "message": str(exc)}), 503

    return jsonify({"message": "Custom application metrics published to CloudWatch."})
