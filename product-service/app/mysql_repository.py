"""MySQL 8.4 repository implementation for the Product Service."""

from datetime import datetime, timezone
from decimal import Decimal
import logging
import time
from typing import Any

import pymysql
from pymysql.cursors import DictCursor
from pymysql.err import OperationalError

from app.validators import InsufficientStockError, ProductNotFoundError

logger = logging.getLogger(__name__)


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    """Normalize MySQL column types (Decimal, naive datetime) to JSON-ready Python primitives."""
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

    price = row["price"]
    if isinstance(price, Decimal):
        price = float(price)

    return {
        "id": int(row["id"]),
        "name": row["name"],
        "description": row["description"],
        "price": round(float(price), 2),
        "stock": int(row["stock"]),
        "created_at": created_iso,
        "updated_at": updated_iso,
    }


class MySQLProductRepository:
    """Parameterized, transaction-safe MySQL repository for Product Service."""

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
        seed_sample_data: bool = False,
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
        if auto_init or seed_sample_data:
            self._init_with_retry(auto_init, seed_sample_data, init_retries, init_retry_delay)

    def _init_with_retry(
        self, auto_init: bool, seed_sample_data: bool, retries: int, delay: float
    ) -> None:
        """Wait for MySQL readiness during Swarm/Compose cold starts without crash-looping."""
        attempts = max(1, int(retries))
        for attempt in range(1, attempts + 1):
            try:
                if auto_init:
                    self.ensure_schema()
                if seed_sample_data:
                    self._seed_if_empty()
                return
            except OperationalError as exc:
                if attempt >= attempts:
                    raise
                logger.warning(
                    "MySQL not ready yet (attempt %d/%d): %s. Retrying in %.1fs...",
                    attempt,
                    attempts,
                    exc,
                    delay,
                )
                time.sleep(delay)

    def _get_connection(self):
        return pymysql.connect(**self._conn_params)

    def ensure_schema(self) -> None:
        """Idempotently ensure the `products` table exists."""
        ddl = """
        CREATE TABLE IF NOT EXISTS products (
          id INT UNSIGNED NOT NULL AUTO_INCREMENT,
          name VARCHAR(120) NOT NULL,
          description TEXT NOT NULL,
          price DECIMAL(10, 2) NOT NULL,
          stock INT NOT NULL DEFAULT 0,
          created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
          PRIMARY KEY (id),
          CONSTRAINT chk_products_price_positive CHECK (price > 0),
          CONSTRAINT chk_products_stock_non_negative CHECK (stock >= 0),
          INDEX idx_products_name (name),
          INDEX idx_products_stock (stock)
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

    def _seed_if_empty(self) -> None:
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS cnt FROM products")
                row = cursor.fetchone()
                if row and row["cnt"] > 0:
                    return
                samples = [
                    ("Edge Compute Node X1", "Compact ARM64 edge compute appliance for distributed container workloads.", 499.00, 25),
                    ("NVMe Storage Cartridge 2TB", "Hot-swappable enterprise NVMe module for stateful cluster nodes.", 249.50, 40),
                    ("Managed Hardware Load Balancer", "Dual-10GbE L4/L7 traffic distribution appliance with TLS offload.", 899.00, 12),
                ]
                cursor.executemany(
                    "INSERT INTO products (name, description, price, stock) VALUES (%s, %s, %s, %s)",
                    samples,
                )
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

    def list_all(self, search: str | None = None, in_stock_only: bool = False) -> list[dict[str, Any]]:
        """Return products ordered by ID with optional parameterized search and stock filters."""
        clauses: list[str] = []
        params: list[Any] = []

        if search and search.strip():
            like_term = f"%{search.strip()}%"
            clauses.append("(name LIKE %s OR description LIKE %s)")
            params.extend([like_term, like_term])

        if in_stock_only:
            clauses.append("stock > 0")

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            "SELECT id, name, description, price, stock, created_at, updated_at "
            f"FROM products {where_sql} ORDER BY id ASC"
        )

        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(sql, tuple(params))
                rows = cursor.fetchall()
            return [_serialize_row(row) for row in rows]
        finally:
            conn.close()

    def get_by_id(self, product_id: int) -> dict[str, Any]:
        """Fetch a single product by ID or raise ProductNotFoundError."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id, name, description, price, stock, created_at, updated_at "
                    "FROM products WHERE id = %s",
                    (product_id,),
                )
                row = cursor.fetchone()
            if row is None:
                raise ProductNotFoundError(f"Product with id {product_id} was not found.")
            return _serialize_row(row)
        finally:
            conn.close()

    def create(self, name: str, description: str, price: float, stock: int) -> dict[str, Any]:
        """Insert a new product and return the persisted record."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO products (name, description, price, stock) VALUES (%s, %s, %s, %s)",
                    (name, description, round(float(price), 2), int(stock)),
                )
                new_id = cursor.lastrowid
                cursor.execute(
                    "SELECT id, name, description, price, stock, created_at, updated_at "
                    "FROM products WHERE id = %s",
                    (new_id,),
                )
                row = cursor.fetchone()
            conn.commit()
            return _serialize_row(row)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def update(self, product_id: int, fields: dict[str, Any]) -> dict[str, Any]:
        """Update allowed columns of an existing product."""
        allowed = ("name", "description", "price", "stock")
        set_parts: list[str] = []
        params: list[Any] = []
        for col in allowed:
            if col in fields:
                set_parts.append(f"{col} = %s")
                params.append(fields[col])

        if not set_parts:
            return self.get_by_id(product_id)

        params.append(product_id)
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT id FROM products WHERE id = %s FOR UPDATE", (product_id,))
                if cursor.fetchone() is None:
                    raise ProductNotFoundError(f"Product with id {product_id} was not found.")

                cursor.execute(
                    f"UPDATE products SET {', '.join(set_parts)} WHERE id = %s",
                    tuple(params),
                )
                cursor.execute(
                    "SELECT id, name, description, price, stock, created_at, updated_at "
                    "FROM products WHERE id = %s",
                    (product_id,),
                )
                row = cursor.fetchone()
            conn.commit()
            return _serialize_row(row)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def adjust_stock(self, product_id: int, delta: int | None = None, stock: int | None = None) -> dict[str, Any]:
        """Atomically adjust stock using InnoDB row-level locking (`FOR UPDATE`)."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id, stock FROM products WHERE id = %s FOR UPDATE",
                    (product_id,),
                )
                current = cursor.fetchone()
                if current is None:
                    raise ProductNotFoundError(f"Product with id {product_id} was not found.")

                current_stock = int(current["stock"])
                if delta is not None:
                    new_stock = current_stock + int(delta)
                    if new_stock < 0:
                        raise InsufficientStockError(
                            f"Insufficient stock for product {product_id}: "
                            f"available={current_stock}, requested_deduction={abs(delta)}."
                        )
                elif stock is not None:
                    if int(stock) < 0:
                        raise InsufficientStockError("Stock cannot be negative.")
                    new_stock = int(stock)
                else:
                    new_stock = current_stock

                cursor.execute(
                    "UPDATE products SET stock = %s WHERE id = %s",
                    (new_stock, product_id),
                )
                cursor.execute(
                    "SELECT id, name, description, price, stock, created_at, updated_at "
                    "FROM products WHERE id = %s",
                    (product_id,),
                )
                row = cursor.fetchone()
            conn.commit()
            return _serialize_row(row)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def delete(self, product_id: int) -> dict[str, Any]:
        """Delete a product by ID inside a transaction and return the deleted record."""
        conn = self._get_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id, name, description, price, stock, created_at, updated_at "
                    "FROM products WHERE id = %s FOR UPDATE",
                    (product_id,),
                )
                row = cursor.fetchone()
                if row is None:
                    raise ProductNotFoundError(f"Product with id {product_id} was not found.")
                cursor.execute("DELETE FROM products WHERE id = %s", (product_id,))
            conn.commit()
            return _serialize_row(row)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
