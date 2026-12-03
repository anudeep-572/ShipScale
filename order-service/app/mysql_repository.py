"""MySQL 8.4 repository implementation for the Order Service."""

from datetime import datetime, timezone
from decimal import Decimal
import logging
import time
from typing import Any

import pymysql
from pymysql.cursors import DictCursor
from pymysql.err import OperationalError

from app.validators import OrderConflictError, OrderNotFoundError, TERMINAL_STATUSES

logger = logging.getLogger(__name__)


def _serialize_order(row: dict[str, Any]) -> dict[str, Any]:
    """Normalize MySQL row types into JSON-ready primitives."""
    created_at = row["created_at"]
    updated_at = row["updated_at"]
    if isinstance(created_at, datetime):
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        created_iso = created_at.isoformat()
    else:
        created_iso = str(created_at)

    if isinstance(updated_at, datetime):
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        updated_iso = updated_at.isoformat()
    else:
        updated_iso = str(updated_at)

    unit_price = row["unit_price"]
    total_price = row["total_price"]
    if isinstance(unit_price, Decimal):
        unit_price = float(unit_price)
    if isinstance(total_price, Decimal):
        total_price = float(total_price)

    return {
        "id": int(row["id"]),
        "product_id": int(row["product_id"]),
        "product_name": row["product_name"],
        "unit_price": round(float(unit_price), 2),
        "quantity": int(row["quantity"]),
        "total_price": round(float(total_price), 2),
        "status": row["status"],
        "created_at": created_iso,
        "updated_at": updated_iso,
    }


class MySQLOrderRepository:
    """Parameterized, transaction-safe MySQL repository for Order Service."""

    backend_name = "mysql"

    def __init__(
        self,
        host: str,
        port: int,
        user: str,
        password: str,
        database: str,
        connect_timeout: int = 5,
        auto_init: bool = True,
        init_retries: int = 12,
        init_retry_delay: float = 3.0,
    ) -> None:
        self._conn_params = {
            "host": host,
            "port": int(port),
            "user": user,
            "password": password,
            "database": database,
            "charset": "utf8mb4",
            "connect_timeout": int(connect_timeout),
            "cursorclass": DictCursor,
            "autocommit": False,
        }
        if auto_init:
            attempts = max(1, int(init_retries))
            for attempt in range(1, attempts + 1):
                try:
                    self.ensure_schema()
                    return
                except OperationalError as exc:
                    if attempt >= attempts:
                        raise
                    logger.warning(
                        "MySQL not ready yet (attempt %d/%d): %s. Retrying in %.1fs...",
                        attempt,
                        attempts,
                        exc,
                        init_retry_delay,
                    )
                    time.sleep(init_retry_delay)

    def _get_connection(self):
        return pymysql.connect(**self._conn_params)

    def ensure_schema(self) -> None:
        """Idempotently ensure the `orders` table exists."""
        ddl = """
        CREATE TABLE IF NOT EXISTS orders (
          id INT UNSIGNED NOT NULL AUTO_INCREMENT,
          product_id INT UNSIGNED NOT NULL,
          product_name VARCHAR(120) NOT NULL,
          unit_price DECIMAL(10, 2) NOT NULL,
          quantity INT NOT NULL,
          total_price DECIMAL(12, 2) NOT NULL,
          status ENUM(
            'PENDING',
            'CONFIRMED',
            'PROCESSING',
            'SHIPPED',
            'DELIVERED',
            'CANCELLED'
          ) NOT NULL DEFAULT 'CONFIRMED',
          created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
          PRIMARY KEY (id),
          CONSTRAINT chk_orders_quantity_positive CHECK (quantity > 0),
          CONSTRAINT chk_orders_total_non_negative CHECK (total_price >= 0),
          INDEX idx_orders_product_id (product_id),
          INDEX idx_orders_status (status),
          INDEX idx_orders_created_at (created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(ddl)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def ping(self) -> bool:
        """Check live MySQL connectivity without raising."""
        try:
            conn = self._get_connection()
            try:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT 1")
                return True
            finally:
                conn.close()
        except Exception as exc:
            logger.warning("MySQL ping failed: %s", exc)
            return False

    def list_all(
        self, status: str | None = None, product_id: int | None = None
    ) -> list[dict[str, Any]]:
        """Return orders sorted by ID with optional parameterized filters."""
        clauses: list[str] = []
        params: list[Any] = []

        if status and status.strip():
            clauses.append("status = %s")
            params.append(status.strip().upper())

        if product_id is not None:
            clauses.append("product_id = %s")
            params.append(int(product_id))

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            "SELECT id, product_id, product_name, unit_price, quantity, "
            "total_price, status, created_at, updated_at "
            f"FROM orders {where_sql} ORDER BY id ASC"
        )

        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                rows = cursor.fetchall()
            return [_serialize_order(row) for row in rows]
        finally:
            conn.close()

    def get_by_id(self, order_id: int) -> dict[str, Any]:
        """Return a single order by ID or raise OrderNotFoundError."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id, product_id, product_name, unit_price, quantity, "
                    "total_price, status, created_at, updated_at "
                    "FROM orders WHERE id = %s",
                    (order_id,),
                )
                row = cursor.fetchone()
            if row is None:
                raise OrderNotFoundError(f"Order with id {order_id} was not found.")
            return _serialize_order(row)
        finally:
            conn.close()

    def create(
        self,
        product_id: int,
        product_name: str,
        unit_price: float,
        quantity: int,
        status: str = "CONFIRMED",
    ) -> dict[str, Any]:
        """Persist a new order in MySQL and return the created row."""
        total_price = round(float(unit_price) * int(quantity), 2)
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO orders (product_id, product_name, unit_price, quantity, total_price, status) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (
                        int(product_id),
                        product_name,
                        round(float(unit_price), 2),
                        int(quantity),
                        total_price,
                        status,
                    ),
                )
                new_id = cursor.lastrowid
                cursor.execute(
                    "SELECT id, product_id, product_name, unit_price, quantity, "
                    "total_price, status, created_at, updated_at "
                    "FROM orders WHERE id = %s",
                    (new_id,),
                )
                row = cursor.fetchone()
            conn.commit()
            return _serialize_order(row)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def update_status(self, order_id: int, new_status: str) -> tuple[dict[str, Any], str]:
        """Atomically validate state transition and update order status."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id, status FROM orders WHERE id = %s FOR UPDATE",
                    (order_id,),
                )
                current = cursor.fetchone()
                if current is None:
                    raise OrderNotFoundError(f"Order with id {order_id} was not found.")

                previous_status = current["status"]
                if previous_status in TERMINAL_STATUSES and new_status != previous_status:
                    raise OrderConflictError(
                        f"Order {order_id} is already in terminal status '{previous_status}' "
                        f"and cannot transition to '{new_status}'."
                    )

                cursor.execute(
                    "UPDATE orders SET status = %s WHERE id = %s",
                    (new_status, order_id),
                )
                cursor.execute(
                    "SELECT id, product_id, product_name, unit_price, quantity, "
                    "total_price, status, created_at, updated_at "
                    "FROM orders WHERE id = %s",
                    (order_id,),
                )
                row = cursor.fetchone()
            conn.commit()
            return _serialize_order(row), previous_status
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
