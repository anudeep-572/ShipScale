"""HTTP client for communicating with the Product Service REST API."""

from typing import Any

import requests

from app.validators import (
    OrderConflictError,
    UpstreamProductNotFoundError,
    UpstreamUnavailableError,
)


class ProductServiceClient:
    """Encapsulates all REST communication with Product Service."""

    def __init__(self, base_url: str, timeout_seconds: float = 3.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._session = requests.Session()

    def get_product(self, product_id: int) -> dict[str, Any]:
        """Fetch product details by ID from Product Service."""
        url = f"{self.base_url}/products/{product_id}"
        try:
            response = self._session.get(url, timeout=self.timeout_seconds)
        except requests.RequestException as exc:
            raise UpstreamUnavailableError(
                f"Unable to reach Product Service at {self.base_url}: {exc}"
            ) from exc

        if response.status_code == 404:
            raise UpstreamProductNotFoundError(
                f"Product with id {product_id} does not exist in Product Service."
            )
        if response.status_code >= 500:
            raise UpstreamUnavailableError(
                f"Product Service returned error {response.status_code}."
            )
        if response.status_code != 200:
            raise UpstreamUnavailableError(
                f"Unexpected response {response.status_code} from Product Service."
            )

        return response.json()

    def adjust_stock(self, product_id: int, delta: int) -> dict[str, Any]:
        """Atomically adjust product stock via Product Service."""
        url = f"{self.base_url}/products/{product_id}/stock"
        try:
            response = self._session.patch(
                url,
                json={"delta": delta},
                timeout=self.timeout_seconds,
            )
        except requests.RequestException as exc:
            raise UpstreamUnavailableError(
                f"Unable to reach Product Service at {self.base_url}: {exc}"
            ) from exc

        if response.status_code == 404:
            raise UpstreamProductNotFoundError(
                f"Product with id {product_id} does not exist in Product Service."
            )
        if response.status_code == 409:
            body = response.json() if response.content else {}
            raise OrderConflictError(
                body.get("message", "Insufficient product stock to fulfill order.")
            )
        if response.status_code != 200:
            raise UpstreamUnavailableError(
                f"Product Service stock update failed with status {response.status_code}."
            )

        return response.json()

    def check_health(self) -> dict[str, Any]:
        """Query Product Service health endpoint."""
        url = f"{self.base_url}/health"
        try:
            response = self._session.get(url, timeout=self.timeout_seconds)
            if response.status_code == 200:
                data = response.json()
                return {
                    "reachable": True,
                    "status": data.get("status", "healthy"),
                    "instance_id": data.get("instance_id"),
                }
            return {"reachable": False, "status_code": response.status_code}
        except requests.RequestException as exc:
            return {"reachable": False, "error": str(exc)}
