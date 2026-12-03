"""Unit tests for the ShipScale Swarm Control Plane API."""

import pytest

from app import create_app
from app.swarm_client import ServiceNotAllowedError, SwarmClient, SwarmUnavailableError


class FakeSwarmClient(SwarmClient):
    """In-memory fake Swarm client for testing control-plane security and validation."""

    def __init__(self, active: bool = True):
        super().__init__(stack_name="shipscale", allowed_services=("product-service", "order-service", "frontend"))
        self.active = active
        self.replicas = {
            "shipscale_product-service": 3,
            "shipscale_order-service": 2,
            "shipscale_frontend": 2,
        }

    def is_swarm_active(self) -> bool:
        return self.active

    def list_nodes(self):
        if not self.active:
            raise SwarmUnavailableError("Swarm inactive")
        return [
            {
                "id": "node11111111",
                "hostname": "ip-10-0-1-10",
                "role": "manager",
                "availability": "active",
                "state": "ready",
                "manager_status": "leader",
                "running_tasks": 4,
            },
            {
                "id": "node22222222",
                "hostname": "ip-10-0-1-11",
                "role": "worker",
                "availability": "active",
                "state": "ready",
                "manager_status": None,
                "running_tasks": 3,
            },
        ]

    def list_services(self):
        if not self.active:
            raise SwarmUnavailableError("Swarm inactive")
        return [
            {
                "id": "svc1",
                "name": name,
                "short_name": name.replace("shipscale_", ""),
                "scalable": True,
                "desired_replicas": count,
                "running_replicas": count,
                "image": "shipscale/test:1.0.0",
            }
            for name, count in self.replicas.items()
        ]

    def scale_service(self, service_name: str, replicas: int):
        full_name = self._resolve_service_name(service_name)
        if not isinstance(replicas, int) or isinstance(replicas, bool):
            raise ValueError("replicas must be an integer.")
        if replicas < 1 or replicas > 10:
            raise ValueError("replicas must be between 1 and 10.")
        prev = self.replicas[full_name]
        self.replicas[full_name] = replicas
        return {
            "service": full_name,
            "previous_replicas": prev,
            "desired_replicas": replicas,
        }


@pytest.fixture
def client():
    app = create_app(
        {"TESTING": True, "CONTROL_API_TOKEN": "test-secret-token", "CLOUDWATCH_ENABLED": False},
        swarm_client=FakeSwarmClient(),
    )
    with app.test_client() as test_client:
        yield test_client


def test_health_and_nodes_and_services(client):
    health = client.get("/health")
    assert health.status_code == 200
    assert health.get_json()["swarm_active"] is True

    nodes = client.get("/api/control/nodes")
    assert nodes.status_code == 200
    assert nodes.get_json()["count"] == 2

    services = client.get("/api/control/services")
    assert services.status_code == 200
    assert services.get_json()["count"] == 3


def test_scale_requires_valid_token(client):
    missing_tok = client.post("/api/control/scale", json={"service": "product-service", "replicas": 5})
    assert missing_tok.status_code == 401

    bad_tok = client.post(
        "/api/control/scale",
        headers={"X-Control-Token": "wrong"},
        json={"service": "product-service", "replicas": 5},
    )
    assert bad_tok.status_code == 401


def test_scale_fails_closed_when_token_not_configured():
    app = create_app(
        {"TESTING": True, "CONTROL_API_TOKEN": ""},
        swarm_client=FakeSwarmClient(),
    )
    with app.test_client() as c:
        resp = c.post(
            "/api/control/scale",
            headers={"X-Control-Token": "anything"},
            json={"service": "product-service", "replicas": 4},
        )
        assert resp.status_code == 503


def test_scale_allowlist_and_bounds_and_success(client):
    forbidden = client.post(
        "/api/control/scale",
        headers={"X-Control-Token": "test-secret-token"},
        json={"service": "mysql", "replicas": 2},
    )
    assert forbidden.status_code == 403

    out_of_bounds = client.post(
        "/api/control/scale",
        headers={"X-Control-Token": "test-secret-token"},
        json={"service": "product-service", "replicas": 99},
    )
    assert out_of_bounds.status_code == 400

    ok_up = client.post(
        "/api/control/scale",
        headers={"X-Control-Token": "test-secret-token"},
        json={"service": "product-service", "replicas": 5},
    )
    assert ok_up.status_code == 200
    assert ok_up.get_json()["previous_replicas"] == 3
    assert ok_up.get_json()["desired_replicas"] == 5


def test_monitoring_returns_503_when_cloudwatch_disabled(client):
    resp = client.get("/api/control/monitoring")
    assert resp.status_code == 503
    assert resp.get_json()["configured"] is False


def test_monitoring_with_mocked_cloudwatch_client():
    from datetime import datetime, timezone
    from app.cloudwatch_client import CloudWatchClient

    class FakeBotoCloudWatch:
        def __init__(self):
            self.published = None

        def get_metric_data(self, **_kwargs):
            ts = datetime(2026, 12, 2, 13, 0, tzinfo=timezone.utc)
            return {
                "MetricDataResults": [
                    {"Id": "cpu", "Values": [24.5], "Timestamps": [ts]},
                    {"Id": "mem", "Values": [48.2], "Timestamps": [ts]},
                    {"Id": "disk", "Values": [31.0], "Timestamps": [ts]},
                    {"Id": "net_in", "Values": [20480.0], "Timestamps": [ts]},
                    {"Id": "net_out", "Values": [10240.0], "Timestamps": [ts]},
                ]
            }

        def put_metric_data(self, Namespace, MetricData):
            self.published = (Namespace, MetricData)

    fake_boto = FakeBotoCloudWatch()
    cw = CloudWatchClient(region="us-east-1", instance_id="i-0123456789abcdef0", boto_client=fake_boto)
    app = create_app(
        {"TESTING": True, "CONTROL_API_TOKEN": "tok", "CLOUDWATCH_ENABLED": True},
        swarm_client=FakeSwarmClient(),
        cloudwatch_client=cw,
    )
    with app.test_client() as c:
        resp = c.get("/api/control/monitoring")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["configured"] is True
        assert data["cpu_percent"] == 24.5
        assert data["memory_percent"] == 48.2
        assert data["disk_percent"] == 31.0
        assert len(data["series"]) == 1

        pub = c.post(
            "/api/control/monitoring/publish",
            headers={"X-Control-Token": "tok"},
            json={"healthy_services": 2, "avg_latency_ms": 12.4, "error_count": 0},
        )
        assert pub.status_code == 200
        assert fake_boto.published[0] == "ShipScale/Application"

