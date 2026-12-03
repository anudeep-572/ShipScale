"""Unit and HTTP integration tests for the Order Service."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading

import pytest

from app import create_app
from app.validators import (
    OrderConflictError,
    UpstreamProductNotFoundError,
    UpstreamUnavailableError,
)


class FakeProductClient:
    """In-memory stub simulating Product Service REST behavior for unit tests."""

    def __init__(self, available: bool = True):
        self.available = available
        self.products = {
            1: {"id": 1, "name": "Compute Node", "price": 150.0, "stock": 10},
            2: {"id": 2, "name": "Empty Item", "price": 50.0, "stock": 0},
        }

    def get_product(self, product_id: int):
        if not self.available:
            raise UpstreamUnavailableError("Product Service down")
        if product_id not in self.products:
            raise UpstreamProductNotFoundError(f"Product {product_id} not found")
        return dict(self.products[product_id])

    def adjust_stock(self, product_id: int, delta: int):
        if not self.available:
            raise UpstreamUnavailableError("Product Service down")
        if product_id not in self.products:
            raise UpstreamProductNotFoundError(f"Product {product_id} not found")
        new_stock = self.products[product_id]["stock"] + delta
        if new_stock < 0:
            raise OrderConflictError("Insufficient stock")
        self.products[product_id]["stock"] = new_stock
        return dict(self.products[product_id])

    def check_health(self):
        return {"reachable": self.available, "status": "healthy" if self.available else "down"}


@pytest.fixture
def fake_product_client():
    return FakeProductClient()


@pytest.fixture
def client(fake_product_client):
    app = create_app({"TESTING": True, "STORAGE_BACKEND": "memory"}, product_client=fake_product_client)
    with app.test_client() as test_client:
        yield test_client


def test_health_check_and_deep_check(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "healthy"
    assert data["service"] == "order-service"
    assert resp.headers.get("X-Service-Name") == "order-service"

    deep_resp = client.get("/health?deep=true")
    assert deep_resp.status_code == 200
    assert deep_resp.get_json()["dependencies"]["product_service"]["reachable"] is True


def test_create_order_deducts_stock_and_calculates_total(client, fake_product_client):
    resp = client.post("/orders", json={"product_id": 1, "quantity": 3})
    assert resp.status_code == 201
    order = resp.get_json()
    assert order["id"] == 1
    assert order["product_id"] == 1
    assert order["product_name"] == "Compute Node"
    assert order["unit_price"] == 150.0
    assert order["quantity"] == 3
    assert order["total_price"] == 450.0
    assert order["status"] == "CONFIRMED"
    assert fake_product_client.products[1]["stock"] == 7


def test_create_order_insufficient_stock_returns_409(client):
    resp = client.post("/orders", json={"product_id": 2, "quantity": 1})
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "Conflict"


def test_create_order_unknown_product_returns_404(client):
    resp = client.post("/orders", json={"product_id": 999, "quantity": 1})
    assert resp.status_code == 404


def test_create_order_upstream_unavailable_returns_503(fake_product_client):
    fake_product_client.available = False
    app = create_app({"TESTING": True, "STORAGE_BACKEND": "memory"}, product_client=fake_product_client)
    with app.test_client() as c:
        resp = c.post("/orders", json={"product_id": 1, "quantity": 1})
        assert resp.status_code == 503


def test_create_order_validation_errors(client):
    resp = client.post("/orders", json={"product_id": -1, "quantity": 0})
    assert resp.status_code == 400
    assert set(resp.get_json()["details"].keys()) == {"product_id", "quantity"}


def test_list_and_get_orders(client):
    client.post("/orders", json={"product_id": 1, "quantity": 2})
    client.post("/orders", json={"product_id": 1, "quantity": 1})

    list_resp = client.get("/orders")
    assert list_resp.status_code == 200
    assert list_resp.get_json()["count"] == 2

    get_resp = client.get("/orders/1")
    assert get_resp.status_code == 200
    assert get_resp.get_json()["quantity"] == 2

    missing_resp = client.get("/orders/99")
    assert missing_resp.status_code == 404


def test_update_order_status_and_terminal_guard(client):
    client.post("/orders", json={"product_id": 1, "quantity": 1})

    ship_resp = client.put("/orders/1", json={"status": "SHIPPED"})
    assert ship_resp.status_code == 200
    assert ship_resp.get_json()["status"] == "SHIPPED"

    deliver_resp = client.put("/orders/1", json={"status": "DELIVERED"})
    assert deliver_resp.status_code == 200
    assert deliver_resp.get_json()["status"] == "DELIVERED"

    # Cannot transition out of terminal DELIVERED state
    conflict_resp = client.delete("/orders/1")
    assert conflict_resp.status_code == 409


def test_cancel_order_restores_stock_once(client, fake_product_client):
    client.post("/orders", json={"product_id": 1, "quantity": 4})
    assert fake_product_client.products[1]["stock"] == 6

    cancel_resp = client.delete("/orders/1")
    assert cancel_resp.status_code == 200
    assert cancel_resp.get_json()["order"]["status"] == "CANCELLED"
    assert fake_product_client.products[1]["stock"] == 10

    # Idempotent second DELETE does not double-restore stock
    second_resp = client.delete("/orders/1")
    assert second_resp.status_code == 200
    assert fake_product_client.products[1]["stock"] == 10


def test_real_http_client_integration():
    """Verify ProductServiceClient communicates cleanly over real HTTP."""
    state = {"stock": 5}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            if self.path == "/products/10":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    json.dumps(
                        {"id": 10, "name": "HTTP Test Pod", "price": 75.0, "stock": state["stock"]}
                    ).encode()
                )
            else:
                self.send_response(404)
                self.end_headers()

        def do_PATCH(self):
            if self.path == "/products/10/stock":
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length))
                state["stock"] += body["delta"]
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"id": 10, "stock": state["stock"]}).encode())
            else:
                self.send_response(404)
                self.end_headers()

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        app = create_app(
            {
                "TESTING": True,
                "STORAGE_BACKEND": "memory",
                "PRODUCT_SERVICE_URL": f"http://127.0.0.1:{port}",
            }
        )
        with app.test_client() as c:
            resp = c.post("/orders", json={"product_id": 10, "quantity": 2})
            assert resp.status_code == 201
            assert resp.get_json()["total_price"] == 150.0
            assert state["stock"] == 3

            cancel_resp = c.delete("/orders/1")
            assert cancel_resp.status_code == 200
            assert state["stock"] == 5
    finally:
        server.shutdown()
        server.server_close()


def test_mysql_order_repository_serialization_and_ping_failure():
    from datetime import datetime
    from decimal import Decimal
    from app.mysql_repository import MySQLOrderRepository, _serialize_order

    serialized = _serialize_order(
        {
            "id": 9,
            "product_id": 2,
            "product_name": "NVMe Cartridge",
            "unit_price": Decimal("249.50"),
            "quantity": 2,
            "total_price": Decimal("499.00"),
            "status": "CONFIRMED",
            "created_at": datetime(2026, 12, 1, 10, 0, 0),
            "updated_at": datetime(2026, 12, 1, 10, 0, 0),
        }
    )
    assert serialized["id"] == 9
    assert serialized["total_price"] == 499.0
    assert serialized["created_at"].endswith("+00:00")

    repo = MySQLOrderRepository(
        host="127.0.0.1",
        port=59999,
        user="bad",
        password="bad",
        database="none",
        connect_timeout=1,
        auto_init=False,
    )
    assert repo.ping() is False

