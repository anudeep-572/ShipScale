"""Safe Docker Swarm API client for node inspection and allowlisted service scaling."""

from typing import Any

import docker
from docker.errors import APIError, DockerException, NotFound


class SwarmUnavailableError(Exception):
    """Raised when Docker Swarm is inactive or Docker socket is unreachable."""


class ServiceNotAllowedError(Exception):
    """Raised when a service is outside the scaling allowlist."""


class SwarmServiceNotFoundError(Exception):
    """Raised when a requested Swarm service does not exist."""


class SwarmClient:
    """Wraps Docker Engine SDK operations with strict allowlisting and zero shell execution."""

    def __init__(
        self,
        stack_name: str = "shipscale",
        allowed_services: tuple[str, ...] = ("product-service", "order-service", "frontend"),
        min_replicas: int = 1,
        max_replicas: int = 10,
        docker_client: Any = None,
    ) -> None:
        self.stack_name = stack_name
        self.allowed_services = set(allowed_services)
        self.min_replicas = min_replicas
        self.max_replicas = max_replicas
        self._client = docker_client

    def _get_client(self):
        if self._client is not None:
            return self._client
        try:
            client = docker.from_env()
            client.ping()
            return client
        except DockerException as exc:
            raise SwarmUnavailableError(f"Docker Engine unreachable: {exc}") from exc

    def _resolve_service_name(self, short_or_full_name: str) -> str:
        clean = (short_or_full_name or "").strip()
        prefix = f"{self.stack_name}_"
        short_name = clean[len(prefix):] if clean.startswith(prefix) else clean
        if short_name not in self.allowed_services:
            raise ServiceNotAllowedError(
                f"Service '{short_or_full_name}' is not allowlisted for scaling. "
                f"Allowed: {sorted(self.allowed_services)}"
            )
        return f"{prefix}{short_name}"

    def is_swarm_active(self) -> bool:
        try:
            info = self._get_client().info()
            return info.get("Swarm", {}).get("LocalNodeState") == "active"
        except Exception:
            return False

    def list_nodes(self) -> list[dict[str, Any]]:
        """Return sanitized Swarm Manager/Worker node metadata and running task counts."""
        client = self._get_client()
        try:
            info = client.info()
            if info.get("Swarm", {}).get("LocalNodeState") != "active":
                raise SwarmUnavailableError("Docker Swarm is not active on this host.")

            nodes = client.nodes.list()
            tasks = client.api.tasks(filters={"desired-state": "running"})
        except SwarmUnavailableError:
            raise
        except DockerException as exc:
            raise SwarmUnavailableError(f"Failed to query Swarm nodes: {exc}") from exc

        running_by_node: dict[str, int] = {}
        for task in tasks:
            if task.get("Status", {}).get("State") == "running":
                nid = task.get("NodeID")
                if nid:
                    running_by_node[nid] = running_by_node.get(nid, 0) + 1

        results: list[dict[str, Any]] = []
        for node in nodes:
            attrs = node.attrs
            spec = attrs.get("Spec", {})
            desc = attrs.get("Description", {})
            status = attrs.get("Status", {})
            mgr = attrs.get("ManagerStatus") or {}
            node_id = attrs.get("ID", "")
            results.append(
                {
                    "id": node_id[:12],
                    "hostname": desc.get("Hostname", "unknown"),
                    "role": spec.get("Role", "worker"),
                    "availability": spec.get("Availability", "active"),
                    "state": status.get("State", "unknown"),
                    "manager_status": mgr.get("Reachability") or ("leader" if mgr.get("Leader") else None),
                    "running_tasks": running_by_node.get(node_id, 0),
                }
            )
        return results

    def list_services(self) -> list[dict[str, Any]]:
        """List stack services with desired and running replica counts."""
        client = self._get_client()
        prefix = f"{self.stack_name}_"
        try:
            services = client.services.list(filters={"name": prefix})
            tasks = client.api.tasks(filters={"desired-state": "running"})
        except DockerException as exc:
            raise SwarmUnavailableError(f"Failed to query Swarm services: {exc}") from exc

        running_by_svc: dict[str, int] = {}
        for task in tasks:
            if task.get("Status", {}).get("State") == "running":
                sid = task.get("ServiceID")
                if sid:
                    running_by_svc[sid] = running_by_svc.get(sid, 0) + 1

        items: list[dict[str, Any]] = []
        for svc in services:
            attrs = svc.attrs
            spec = attrs.get("Spec", {})
            mode = spec.get("Mode", {}).get("Replicated", {})
            full_name = spec.get("Name", "")
            short_name = full_name[len(prefix):] if full_name.startswith(prefix) else full_name
            items.append(
                {
                    "id": attrs.get("ID", "")[:12],
                    "name": full_name,
                    "short_name": short_name,
                    "scalable": short_name in self.allowed_services,
                    "desired_replicas": mode.get("Replicas", 0),
                    "running_replicas": running_by_svc.get(attrs.get("ID", ""), 0),
                    "image": spec.get("TaskTemplate", {}).get("ContainerSpec", {}).get("Image", ""),
                }
            )
        return sorted(items, key=lambda item: item["name"])

    def scale_service(self, service_name: str, replicas: int) -> dict[str, Any]:
        """Scale an allowlisted Swarm service using the Docker Engine API."""
        full_name = self._resolve_service_name(service_name)
        if not isinstance(replicas, int) or isinstance(replicas, bool):
            raise ValueError("replicas must be an integer.")
        if replicas < self.min_replicas or replicas > self.max_replicas:
            raise ValueError(
                f"replicas must be between {self.min_replicas} and {self.max_replicas}."
            )

        client = self._get_client()
        try:
            service = client.services.get(full_name)
            previous_replicas = (
                service.attrs.get("Spec", {})
                .get("Mode", {})
                .get("Replicated", {})
                .get("Replicas", 0)
            )
            service.scale(replicas)
        except NotFound as exc:
            raise SwarmServiceNotFoundError(
                f"Swarm service '{full_name}' was not found."
            ) from exc
        except APIError as exc:
            raise SwarmUnavailableError(f"Docker Swarm scale API failed: {exc}") from exc
        except DockerException as exc:
            raise SwarmUnavailableError(f"Docker Engine error: {exc}") from exc

        return {
            "service": full_name,
            "previous_replicas": previous_replicas,
            "desired_replicas": replicas,
        }
