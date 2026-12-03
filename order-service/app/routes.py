"""HTTP route handlers for the Order Service."""

from datetime import datetime, timezone
import socket

from flask import Blueprint, current_app, jsonify, request

from app.validators import (
    OrderConflictError,
    OrderNotFoundError,
    UpstreamProductNotFoundError,
    UpstreamUnavailableError,
    ValidationError,
    validate_create_order,
    validate_update_order,
)

health_bp = Blueprint("health", __name__)
orders_bp = Blueprint("orders", __name__)


def _get_json_body():
    """Parse JSON body strictly so malformed JSON triggers a clean 400 error."""
    if not request.is_json:
        raise ValidationError("Content-Type must be application/json.")
    data = request.get_json(silent=True)
    if data is None:
        raise ValidationError("Invalid or empty JSON payload.")
    return data


def _cancel_order_and_restore_stock(repo, product_client, order_id: int) -> tuple[dict, bool]:
    """Cancel an order and restore reserved product stock if not already cancelled.

    Returns `(order_dict, newly_cancelled)`.
    """
    existing = repo.get_by_id(order_id)
    if existing["status"] == "CANCELLED":
        return existing, False
    if existing["status"] == "DELIVERED":
        raise OrderConflictError(
            f"Order {order_id} is already DELIVERED and cannot be cancelled."
        )

    # Restore stock in Product Service before finalizing cancellation
    product_client.adjust_stock(existing["product_id"], existing["quantity"])
    updated, _ = repo.update_status(order_id, "CANCELLED")
    return updated, True


@health_bp.route("/health", methods=["GET"])
def health_check():
    """Return service liveness, storage readiness, and optional Product Service dependency status."""
    repo = current_app.extensions["order_repo"]
    metrics = current_app.extensions["metrics"]
    product_client = current_app.extensions["product_client"]
    storage_ok = repo.ping()

    payload = {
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

    if request.args.get("deep", "false").lower() in ("true", "1", "yes"):
        payload["dependencies"] = {
            "product_service": product_client.check_health(),
        }

    return jsonify(payload), (200 if storage_ok else 503)


@orders_bp.route("/orders", methods=["GET"])
def list_orders():
    """List orders with optional `status` and `product_id` filters."""
    repo = current_app.extensions["order_repo"]
    status_filter = request.args.get("status")
    product_id_raw = request.args.get("product_id")

    product_id: int | None = None
    if product_id_raw is not None:
        try:
            product_id = int(product_id_raw)
        except ValueError:
            return jsonify({"error": "Validation Error", "message": "product_id query param must be an integer."}), 400

    items = repo.list_all(status=status_filter, product_id=product_id)
    return jsonify(
        {
            "orders": items,
            "count": len(items),
            "instance_id": socket.gethostname(),
        }
    )


@orders_bp.route("/orders/<int:order_id>", methods=["GET"])
def get_order(order_id: int):
    """Retrieve a single order by ID."""
    repo = current_app.extensions["order_repo"]
    try:
        order = repo.get_by_id(order_id)
    except OrderNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404

    return jsonify(order)


@orders_bp.route("/orders", methods=["POST"])
def create_order():
    """Validate product availability via Product Service, reserve stock, and create order."""
    repo = current_app.extensions["order_repo"]
    product_client = current_app.extensions["product_client"]

    try:
        payload = _get_json_body()
        validated = validate_create_order(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation Error", "message": exc.message, "details": exc.details}), 400

    product_id = validated["product_id"]
    quantity = validated["quantity"]

    try:
        product = product_client.get_product(product_id)
        if product.get("stock", 0) < quantity:
            raise OrderConflictError(
                f"Insufficient stock for product '{product.get('name', product_id)}': "
                f"available={product.get('stock', 0)}, requested={quantity}."
            )
        product_client.adjust_stock(product_id, -quantity)
    except UpstreamProductNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404
    except OrderConflictError as exc:
        return jsonify({"error": "Conflict", "message": str(exc)}), 409
    except UpstreamUnavailableError as exc:
        return jsonify({"error": "Service Unavailable", "message": str(exc)}), 503

    try:
        order = repo.create(
            product_id=product_id,
            product_name=product["name"],
            unit_price=float(product["price"]),
            quantity=quantity,
            status="CONFIRMED",
        )
    except Exception as exc:
        # Saga compensation: restore reserved stock if local order persistence fails
        current_app.logger.error("Order persistence failed after stock deduction; compensating: %s", exc)
        try:
            product_client.adjust_stock(product_id, quantity)
        except Exception as comp_exc:
            current_app.logger.critical("Stock compensation failed for product %s: %s", product_id, comp_exc)
        return jsonify({"error": "Internal Server Error", "message": "Failed to persist order."}), 500

    return jsonify(order), 201


@orders_bp.route("/orders/<int:order_id>", methods=["PUT"])
def update_order(order_id: int):
    """Update an order's status (restoring stock if cancelled)."""
    repo = current_app.extensions["order_repo"]
    product_client = current_app.extensions["product_client"]

    try:
        payload = _get_json_body()
        validated = validate_update_order(payload)
        new_status = validated["status"]

        if new_status == "CANCELLED":
            updated, _ = _cancel_order_and_restore_stock(repo, product_client, order_id)
            return jsonify(updated)

        updated, _ = repo.update_status(order_id, new_status)
        return jsonify(updated)
    except ValidationError as exc:
        return jsonify({"error": "Validation Error", "message": exc.message, "details": exc.details}), 400
    except OrderNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404
    except OrderConflictError as exc:
        return jsonify({"error": "Conflict", "message": str(exc)}), 409
    except UpstreamProductNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404
    except UpstreamUnavailableError as exc:
        return jsonify({"error": "Service Unavailable", "message": str(exc)}), 503


@orders_bp.route("/orders/<int:order_id>", methods=["DELETE"])
def cancel_order(order_id: int):
    """Cancel an order and restore its reserved stock in Product Service."""
    repo = current_app.extensions["order_repo"]
    product_client = current_app.extensions["product_client"]

    try:
        updated, newly_cancelled = _cancel_order_and_restore_stock(repo, product_client, order_id)
    except OrderNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404
    except OrderConflictError as exc:
        return jsonify({"error": "Conflict", "message": str(exc)}), 409
    except UpstreamProductNotFoundError as exc:
        return jsonify({"error": "Not Found", "message": str(exc)}), 404
    except UpstreamUnavailableError as exc:
        return jsonify({"error": "Service Unavailable", "message": str(exc)}), 503

    message = (
        "Order cancelled and stock restored."
        if newly_cancelled
        else "Order was already cancelled."
    )
    return jsonify({"message": message, "order": updated})
