"""Custom exceptions and input validators for the Product Service."""

from typing import Any


class ValidationError(Exception):
    """Raised when request payload validation fails."""

    def __init__(self, message: str, details: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ProductNotFoundError(Exception):
    """Raised when a requested product does not exist."""


class InsufficientStockError(Exception):
    """Raised when a stock deduction would result in negative stock."""


def validate_create_product(payload: Any) -> dict[str, Any]:
    """Validate and normalize a payload for creating a new product."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    errors: dict[str, str] = {}

    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        errors["name"] = "Product name is required and must be a non-empty string."
    elif len(name.strip()) > 120:
        errors["name"] = "Product name must be 120 characters or fewer."

    description = payload.get("description", "")
    if description is None:
        description = ""
    if not isinstance(description, str):
        errors["description"] = "Description must be a string."
    elif len(description.strip()) > 1000:
        errors["description"] = "Description must be 1000 characters or fewer."

    price = payload.get("price")
    parsed_price: float | None = None
    if price is None or isinstance(price, bool):
        errors["price"] = "Price is required and must be a positive number."
    else:
        try:
            parsed_price = round(float(price), 2)
            if parsed_price <= 0:
                errors["price"] = "Price must be greater than 0."
        except (TypeError, ValueError):
            errors["price"] = "Price must be a valid number."

    stock = payload.get("stock", 0)
    parsed_stock: int | None = None
    if isinstance(stock, bool) or not isinstance(stock, int):
        errors["stock"] = "Stock must be a non-negative integer."
    elif stock < 0:
        errors["stock"] = "Stock cannot be negative."
    else:
        parsed_stock = stock

    if errors:
        raise ValidationError("Invalid product data.", details=errors)

    return {
        "name": name.strip(),
        "description": description.strip(),
        "price": parsed_price,
        "stock": parsed_stock,
    }


def validate_update_product(payload: Any) -> dict[str, Any]:
    """Validate and normalize a payload for updating an existing product."""
    if not isinstance(payload, dict) or not payload:
        raise ValidationError("Request body must be a non-empty JSON object.")

    allowed_fields = {"name", "description", "price", "stock"}
    unknown_fields = set(payload.keys()) - allowed_fields
    if unknown_fields:
        raise ValidationError(
            "Unknown fields in request body.",
            details={"unknown_fields": f"Unsupported fields: {', '.join(sorted(unknown_fields))}"},
        )

    errors: dict[str, str] = {}
    cleaned: dict[str, Any] = {}

    if "name" in payload:
        name = payload["name"]
        if not isinstance(name, str) or not name.strip():
            errors["name"] = "Product name must be a non-empty string."
        elif len(name.strip()) > 120:
            errors["name"] = "Product name must be 120 characters or fewer."
        else:
            cleaned["name"] = name.strip()

    if "description" in payload:
        description = payload["description"]
        if description is None:
            description = ""
        if not isinstance(description, str):
            errors["description"] = "Description must be a string."
        elif len(description.strip()) > 1000:
            errors["description"] = "Description must be 1000 characters or fewer."
        else:
            cleaned["description"] = description.strip()

    if "price" in payload:
        price = payload["price"]
        if price is None or isinstance(price, bool):
            errors["price"] = "Price must be a positive number."
        else:
            try:
                parsed_price = round(float(price), 2)
                if parsed_price <= 0:
                    errors["price"] = "Price must be greater than 0."
                else:
                    cleaned["price"] = parsed_price
            except (TypeError, ValueError):
                errors["price"] = "Price must be a valid number."

    if "stock" in payload:
        stock = payload["stock"]
        if isinstance(stock, bool) or not isinstance(stock, int):
            errors["stock"] = "Stock must be a non-negative integer."
        elif stock < 0:
            errors["stock"] = "Stock cannot be negative."
        else:
            cleaned["stock"] = stock

    if errors:
        raise ValidationError("Invalid product update data.", details=errors)

    return cleaned


def validate_stock_adjustment(payload: Any) -> dict[str, int]:
    """Validate an atomic stock adjustment payload (`delta` or absolute `stock`)."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    has_delta = "delta" in payload
    has_stock = "stock" in payload

    if has_delta == has_stock:
        raise ValidationError("Provide exactly one of 'delta' or 'stock'.")

    if has_delta:
        delta = payload["delta"]
        if isinstance(delta, bool) or not isinstance(delta, int):
            raise ValidationError("Invalid stock delta.", details={"delta": "Delta must be an integer."})
        return {"delta": delta}

    stock = payload["stock"]
    if isinstance(stock, bool) or not isinstance(stock, int) or stock < 0:
        raise ValidationError(
            "Invalid stock value.",
            details={"stock": "Stock must be a non-negative integer."},
        )
    return {"stock": stock}
