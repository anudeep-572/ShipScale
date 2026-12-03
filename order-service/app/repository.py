"""Order data-access repository layer.

Phase 1 provides a thread-safe in-memory repository matching the contract
that Phase 2's MySQL repository will implement.
"""

from datetime import datetime, timezone
import threading
from typing import Any

from app.validators import OrderConflictError, OrderNotFoundError, TERMINAL_STATUSES


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class InMemoryOrderRepository:
    """Thread-safe in-memory order store for Phase 1 development and unit testing."""

    backend_name = "memory"

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._orders: dict[int, dict[str, Any]] = {}
        self._next_id = 1

    def ping(self) -> bool:
        """Verify storage availability."""
        return True

    def list_all(
        self, status: str | None = None, product_id: int | None = None
    ) -> list[dict[str, Any]]:
        """Return orders sorted by ID, optionally filtered by status or product_id."""
        with self._lock:
            items = [dict(order) for order in self._orders.values()]

        if status:
            normalized = status.strip().upper()
            items = [item for item in items if item["status"] == normalized]

        if product_id is not None:
            items = [item for item in items if item["product_id"] == product_id]

        return sorted(items, key=lambda item: item["id"])

    def get_by_id(self, order_id: int) -> dict[str, Any]:
        """Return a single order by ID or raise OrderNotFoundError."""
        with self._lock:
            order = self._orders.get(order_id)
            if order is None:
                raise OrderNotFoundError(f"Order with id {order_id} was not found.")
            return dict(order)

    def create(
        self,
        product_id: int,
        product_name: str,
        unit_price: float,
        quantity: int,
        status: str = "CONFIRMED",
    ) -> dict[str, Any]:
        """Persist a new order record."""
        with self._lock:
            now = _utc_now_iso()
            total_price = round(float(unit_price) * int(quantity), 2)
            order = {
                "id": self._next_id,
                "product_id": int(product_id),
                "product_name": product_name,
                "unit_price": round(float(unit_price), 2),
                "quantity": int(quantity),
                "total_price": total_price,
                "status": status,
                "created_at": now,
                "updated_at": now,
            }
            self._orders[self._next_id] = order
            self._next_id += 1
            return dict(order)

    def update_status(self, order_id: int, new_status: str) -> tuple[dict[str, Any], str]:
        """Update order status and return `(updated_order, previous_status)`."""
        with self._lock:
            order = self._orders.get(order_id)
            if order is None:
                raise OrderNotFoundError(f"Order with id {order_id} was not found.")

            previous_status = order["status"]
            if previous_status in TERMINAL_STATUSES and new_status != previous_status:
                raise OrderConflictError(
                    f"Order {order_id} is already in terminal status '{previous_status}' "
                    f"and cannot transition to '{new_status}'."
                )

            order["status"] = new_status
            order["updated_at"] = _utc_now_iso()
            return dict(order), previous_status
