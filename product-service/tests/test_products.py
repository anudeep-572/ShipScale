"""Unit and API tests for the Product Service."""

import pytest

from app import create_app


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "STORAGE_BACKEND": "memory", "SEED_SAMPLE_DATA": False})
    with app.test_client() as test_client:
        yield test_client


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "healthy"
    assert data["service"] == "product-service"
    assert data["storage"]["backend"] == "memory"
    assert data["storage"]["connected"] is True
    assert "instance_id" in data
    assert response.headers.get("X-Service-Name") == "product-service"
    assert response.headers.get("X-Service-Instance")


def test_create_and_get_product(client):
    payload = {
        "name": "ShipScale Edge Router",
        "description": "High-throughput gateway node",
        "price": 199.99,
        "stock": 15,
    }
    create_resp = client.post("/products", json=payload)
    assert create_resp.status_code == 201
    created = create_resp.get_json()
    assert created["id"] == 1
    assert created["name"] == "ShipScale Edge Router"
    assert created["price"] == 199.99
    assert created["stock"] == 15

    get_resp = client.get("/products/1")
    assert get_resp.status_code == 200
    assert get_resp.get_json()["name"] == "ShipScale Edge Router"


def test_create_product_validation_errors(client):
    resp = client.post("/products", json={"name": "", "price": -5, "stock": -1})
    assert resp.status_code == 400
    data = resp.get_json()
    assert data["error"] == "Validation Error"
    assert set(data["details"].keys()) == {"name", "price", "stock"}


def test_list_products_with_filters(client):
    client.post("/products", json={"name": "Alpha Node", "description": "Compute", "price": 100, "stock": 5})
    client.post("/products", json={"name": "Beta Switch", "description": "Networking", "price": 250, "stock": 0})

    all_resp = client.get("/products")
    assert all_resp.status_code == 200
    assert all_resp.get_json()["count"] == 2

    search_resp = client.get("/products?search=switch")
    assert search_resp.status_code == 200
    assert search_resp.get_json()["count"] == 1
    assert search_resp.get_json()["products"][0]["name"] == "Beta Switch"

    in_stock_resp = client.get("/products?in_stock=true")
    assert in_stock_resp.status_code == 200
    assert in_stock_resp.get_json()["count"] == 1
    assert in_stock_resp.get_json()["products"][0]["name"] == "Alpha Node"


def test_update_product(client):
    client.post("/products", json={"name": "Worker VM", "price": 50, "stock": 10})
    update_resp = client.put("/products/1", json={"price": 65.5, "stock": 20})
    assert update_resp.status_code == 200
    updated = update_resp.get_json()
    assert updated["price"] == 65.5
    assert updated["stock"] == 20
    assert updated["name"] == "Worker VM"


def test_adjust_stock_and_insufficient_stock(client):
    client.post("/products", json={"name": "Storage SSD", "price": 120, "stock": 4})

    deduct_resp = client.patch("/products/1/stock", json={"delta": -3})
    assert deduct_resp.status_code == 200
    assert deduct_resp.get_json()["stock"] == 1

    fail_resp = client.patch("/products/1/stock", json={"delta": -2})
    assert fail_resp.status_code == 409
    assert fail_resp.get_json()["error"] == "Conflict"

    restore_resp = client.patch("/products/1/stock", json={"delta": 5})
    assert restore_resp.status_code == 200
    assert restore_resp.get_json()["stock"] == 6


def test_delete_product_and_not_found(client):
    client.post("/products", json={"name": "Temp Item", "price": 10, "stock": 1})

    del_resp = client.delete("/products/1")
    assert del_resp.status_code == 200
    assert del_resp.get_json()["deleted"]["id"] == 1

    missing_resp = client.get("/products/1")
    assert missing_resp.status_code == 404


def test_mysql_repository_row_serialization_and_ping_failure():
    from datetime import datetime
    from decimal import Decimal
    from app.mysql_repository import MySQLProductRepository, _serialize_row

    serialized = _serialize_row(
        {
            "id": 4,
            "name": "DB Node",
            "description": "MySQL backed",
            "price": Decimal("149.90"),
            "stock": 8,
            "created_at": datetime(2026, 12, 1, 10, 0, 0),
            "updated_at": datetime(2026, 12, 1, 10, 5, 0),
        }
    )
    assert serialized["id"] == 4
    assert serialized["price"] == 149.9
    assert serialized["created_at"].endswith("+00:00")

    repo = MySQLProductRepository(
        host="127.0.0.1",
        port=59999,
        user="bad",
        password="bad",
        database="none",
        connect_timeout=1,
        auto_init=False,
    )
    assert repo.ping() is False

