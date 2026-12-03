"""Custom exceptions and input validators for the Order Service."""

from typing import Any

VALID_ORDER_STATUSES = (
    "PENDING",
    "CONFIRMED",
    "PROCESSING",
    "SHIPPED",
    "DELIVERED",
    "CANCELLED",
)

TERMINAL_STATUSES = {"DELIVERED", "CANCELLED"}


class ValidationError(Exception):
    """Raised when request payload validation fails."""

    def __init__(self, message: str, details: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class OrderNotFoundError(Exception):
    """Raised when a requested order does not exist."""


class OrderConflictError(Exception):
    """Raised when an order operation conflicts with current state or stock."""


class UpstreamUnavailableError(Exception):
    """Raised when Product Service cannot be reached or fails unexpectedly."""


class UpstreamProductNotFoundError(Exception):
    """Raised when the referenced product does not exist in Product Service."""


def validate_create_order(payload: Any) -> dict[str, int]:
    """Validate and normalize a payload for creating a new order."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    errors: dict[str, str] = {}

    product_id = payload.get("product_id")
    if isinstance(product_id, bool) or not isinstance(product_id, int) or product_id <= 0:
        errors["product_id"] = "product_id must be a positive integer."

    quantity = payload.get("quantity")
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        errors["quantity"] = "quantity must be a positive integer greater than 0."

    if errors:
        raise ValidationError("Invalid order data.", details=errors)

    return {"product_id": product_id, "quantity": quantity}


def validate_update_order(payload: Any) -> dict[str, str]:
    """Validate an order status update payload."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    status = payload.get("status")
    if not isinstance(status, str) or not status.strip():
        raise ValidationError(
            "Invalid order update data.",
            details={"status": "status is required and must be a string."},
        )

    normalized = status.strip().upper()
    if normalized not in VALID_ORDER_STATUSES:
        raise ValidationError(
            "Invalid order status.",
            details={
                "status": f"Status must be one of: {', '.join(VALID_ORDER_STATUSES)}."
            },
        )

    return {"status": normalized}
