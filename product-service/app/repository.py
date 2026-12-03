"""Product data-access repository layer.

Phase 1 provides a thread-safe in-memory repository implementing the same
interface that Phase 2's MySQL repository will satisfy, allowing seamless
storage swapping without changing route handlers.
"""

from datetime import datetime, timezone
import threading
from typing import Any

from app.validators import InsufficientStockError, ProductNotFoundError


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class InMemoryProductRepository:
    """Thread-safe in-memory product store for Phase 1 development and unit testing."""

    backend_name = "memory"

    def __init__(self, seed_sample_data: bool = False):
        self._lock = threading.RLock()
        self._products: dict[int, dict[str, Any]] = {}
        self._next_id = 1
        if seed_sample_data:
            self._seed_defaults()

    def _seed_defaults(self) -> None:
        samples = [
            {
                "name": "Edge Compute Node X1",
                "description": "Compact ARM64 edge compute appliance for distributed container workloads.",
                "price": 499.00,
                "stock": 25,
            },
            {
                "name": "NVMe Storage Cartridge 2TB",
                "description": "Hot-swappable enterprise NVMe module for stateful cluster nodes.",
                "price": 249.50,
                "stock": 40,
            },
            {
                "name": "Managed Hardware Load Balancer",
                "description": "Dual-10GbE L4/L7 traffic distribution appliance with TLS offload.",
                "price": 899.00,
                "stock": 12,
            },
        ]
        for item in samples:
            self.create(**item)

    def ping(self) -> bool:
        """Verify storage availability."""
        return True

    def list_all(self, search: str | None = None, in_stock_only: bool = False) -> list[dict[str, Any]]:
        """Return products ordered by ID, optionally filtered by search text or stock availability."""
        with self._lock:
            items = [dict(product) for product in self._products.values()]

        if search:
            term = search.strip().lower()
            items = [
                item
                for item in items
                if term in item["name"].lower() or term in item["description"].lower()
            ]

        if in_stock_only:
            items = [item for item in items if item["stock"] > 0]

        return sorted(items, key=lambda item: item["id"])

    def get_by_id(self, product_id: int) -> dict[str, Any]:
        """Return a single product by ID or raise ProductNotFoundError."""
        with self._lock:
            product = self._products.get(product_id)
            if product is None:
                raise ProductNotFoundError(f"Product with id {product_id} was not found.")
            return dict(product)

    def create(self, name: str, description: str, price: float, stock: int) -> dict[str, Any]:
        """Create and persist a new product."""
        with self._lock:
            now = _utc_now_iso()
            product = {
                "id": self._next_id,
                "name": name,
                "description": description,
                "price": round(float(price), 2),
                "stock": int(stock),
                "created_at": now,
                "updated_at": now,
            }
            self._products[self._next_id] = product
            self._next_id += 1
            return dict(product)

    def update(self, product_id: int, fields: dict[str, Any]) -> dict[str, Any]:
        """Update mutable fields of an existing product."""
        with self._lock:
            product = self._products.get(product_id)
            if product is None:
                raise ProductNotFoundError(f"Product with id {product_id} was not found.")

            for key in ("name", "description", "price", "stock"):
                if key in fields:
                    product[key] = fields[key]
            product["updated_at"] = _utc_now_iso()
            return dict(product)

    def adjust_stock(self, product_id: int, delta: int | None = None, stock: int | None = None) -> dict[str, Any]:
        """Atomically adjust product stock by delta or set an absolute stock count."""
        with self._lock:
            product = self._products.get(product_id)
            if product is None:
                raise ProductNotFoundError(f"Product with id {product_id} was not found.")

            if delta is not None:
                new_stock = product["stock"] + delta
                if new_stock < 0:
                    raise InsufficientStockError(
                        f"Insufficient stock for product {product_id}: "
                        f"available={product['stock']}, requested_deduction={abs(delta)}."
                    )
                product["stock"] = new_stock
            elif stock is not None:
                if stock < 0:
                    raise InsufficientStockError("Stock cannot be negative.")
                product["stock"] = stock

            product["updated_at"] = _utc_now_iso()
            return dict(product)

    def delete(self, product_id: int) -> dict[str, Any]:
        """Delete a product by ID and return the deleted record."""
        with self._lock:
            product = self._products.pop(product_id, None)
            if product is None:
                raise ProductNotFoundError(f"Product with id {product_id} was not found.")
            return dict(product)
