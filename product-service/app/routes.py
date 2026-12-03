"""HTTP route handlers for the Product Service."""

from datetime import datetime, timezone
import socket

from flask import Blueprint, current_app, jsonify, request

from app.validators import (
    InsufficientStockError,
    ProductNotFoundError,
    ValidationError,
    validate_create_product,
    validate_stock_adjustment,
    validate_update_product,
)

health_bp = Blueprint("health", __name__)
products_bp = Blueprint("products", __name__)


def _get_json_body():
    """Parse JSON body strictly so malformed JSON triggers a clean 400 error."""
    if not request.is_json:
        raise ValidationError("Content-Type must be application/json.")
    data = request.get_json(silent=True)
    if data is None:
        raise ValidationError("Invalid or empty JSON payload.")
    return data


@health_bp.route("/health", methods=["GET"])
def health_check():
    """Return service liveness, storage readiness, and runtime metrics."""
    repo = current_app.extensions["product_repo"]
    metrics = current_app.extensions["metrics"]
    storage_ok = repo.ping()

    status_code = 200 if storage_ok else 503
    return (
        jsonify(
            {
                "status": "healthy" if storage_ok else "degraded",
                "service": current_app.config["SERVICE_NAME"],
                "version": current_app.config["SERVICE_VERSION"],
                "instance_id": socket.gethostname(),
                "storage": {
                    "backend": repo.backend_name,
                    "connected": storage_ok,
                },
                "metrics": metrics.snapshot(),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        ),
        status_code,
    )


@products_bp.route("/products", methods=["GET"])
def list_products():
    """List products with optional `search` and `in_stock` filters."""
    repo = current_app.extensions["product_repo"]
    search = request.args.get("search")
    in_stock_param = request.args.get("in_stock", "false").lower()
    in_stock_only = in_stock_param in ("true", "1", "yes")

    items = repo.list_all(search=search, in_stock_only=in_stock_only)
    return jsonify(
        {
            "products": items,
            "count": len(items),
            "instance_id": socket.gethostname(),
        }
    )


@products_bp.route("/products/<int:product_id>", methods=["GET"])
def get_product(product_id: int):
    """Retrieve a single product by ID."""
    repo = current_app.extensions["product_repo"]
    try:
        product = repo.get_by_id(product_id)
    except ProductNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404

    return jsonify(product)


@products_bp.route("/products", methods=["POST"])
def create_product():
    """Create a new product."""
    repo = current_app.extensions["product_repo"]
    try:
        payload = _get_json_body()
        validated = validate_create_product(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation Error", "message": exc.message, "details": exc.details}), 400

    product = repo.create(**validated)
    return jsonify(product), 201


@products_bp.route("/products/<int:product_id>", methods=["PUT"])
def update_product(product_id: int):
    """Update fields of an existing product."""
    repo = current_app.extensions["product_repo"]
    try:
        payload = _get_json_body()
        validated = validate_update_product(payload)
        updated = repo.update(product_id, validated)
    except ValidationError as exc:
        return jsonify({"error": "Validation Error", "message": exc.message, "details": exc.details}), 400
    except ProductNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404

    return jsonify(updated)


@products_bp.route("/products/<int:product_id>/stock", methods=["PATCH"])
def adjust_product_stock(product_id: int):
    """Atomically adjust product stock by delta or set an absolute count."""
    repo = current_app.extensions["product_repo"]
    try:
        payload = _get_json_body()
        validated = validate_stock_adjustment(payload)
        updated = repo.adjust_stock(
            product_id,
            delta=validated.get("delta"),
            stock=validated.get("stock"),
        )
    except ValidationError as exc:
        return jsonify({"error": "Validation Error", "message": exc.message, "details": exc.details}), 400
    except ProductNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404
    except InsufficientStockError as exc:
        return jsonify({"error": "Conflict", "message": str(exc)}), 409

    return jsonify(updated)


@products_bp.route("/products/<int:product_id>", methods=["DELETE"])
def delete_product(product_id: int):
    """Delete an existing product."""
    repo = current_app.extensions["product_repo"]
    try:
        deleted = repo.delete(product_id)
    except ProductNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404

    return jsonify({"message": "Product deleted successfully.", "deleted": deleted})
