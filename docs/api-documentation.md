# ShipScale API Documentation

When deployed behind Nginx, all endpoints are accessible on port `80` (`http://<HOST>/...`). During standalone local development without Nginx, services listen on `:5001` (Product), `:5002` (Order), and `:5003` (Control).

---

## 1. Nginx Gateway Health Routes

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Returns Nginx gateway health (`200 OK`) and `X-Proxy-By: shipscale-nginx`. |
| `GET` | `/health/products` | Proxies to `product-service` `/health`. |
| `GET` | `/health/orders` | Proxies to `order-service` `/health` (supports `?deep=true`). |
| `GET` | `/health/control` | Proxies to `control-service` `/health`. |

---

## 2. Product Service (`/products`)

### `GET /products`
List products with optional `?search=<term>` and `?in_stock=true` query parameters.
- **Response (`200 OK`):**
```json
{
  "products": [
    {
      "id": 1,
      "name": "Edge Compute Node X1",
      "description": "Compact ARM64 edge compute appliance",
      "price": 499.0,
      "stock": 25,
      "created_at": "2026-12-01T12:00:00+00:00",
      "updated_at": "2026-12-01T12:00:00+00:00"
    }
  ],
  "count": 1,
  "instance_id": "a0080460ea1e"
}
```

### `GET /products/<id>`
Retrieve a single product by ID (`200 OK` or `404 Not Found`).

### `POST /products`
Create a product (`201 Created` or `400 Validation Error`).
```json
{
  "name": "ShipScale Gateway Z1",
  "description": "Dual-10GbE edge router",
  "price": 399.00,
  "stock": 10
}
```

### `PUT /products/<id>`
Update one or more fields (`name`, `description`, `price`, `stock`) (`200 OK`, `400`, `404`).

### `PATCH /products/<id>/stock`
Atomically adjust stock using `{"delta": -3}` or set absolute `{"stock": 15}` (`200 OK`, `409 Conflict` if insufficient stock).

### `DELETE /products/<id>`
Delete a product by ID (`200 OK` or `404 Not Found`).

### `GET /health`
Returns service status, `instance_id`, storage connectivity (`mysql` or `memory`), and request metrics.

---

## 3. Order Service (`/orders`)

### `GET /orders`
List orders with optional `?status=<STATUS>` and `?product_id=<ID>` filters.

### `GET /orders/<id>`
Retrieve a single order by ID (`200 OK` or `404 Not Found`).

### `POST /orders`
Validates product existence & stock via Product Service, atomically deducts stock, computes `total_price`, and persists the order (`201 Created`, `400`, `404`, `409 Conflict` on low stock, `503` if Product Service is unreachable).
```json
{
  "product_id": 1,
  "quantity": 2
}
```

### `PUT /orders/<id>`
Update order status (`PENDING`, `CONFIRMED`, `PROCESSING`, `SHIPPED`, `DELIVERED`, `CANCELLED`). Setting `CANCELLED` restores reserved product stock (`200 OK`, `409` on invalid terminal transitions).

### `DELETE /orders/<id>`
Cancels the order (`status = "CANCELLED"`) and restores reserved stock once (`200 OK`, `404`, `409` if already `DELIVERED`).

### `GET /health`
Returns service health; append `?deep=true` to also verify live reachability of Product Service.

---

## 4. Swarm Control Plane Service (`/api/control`)

| Method | Path | Auth | Description |
|---|---|---|---|
| `GET` | `/api/control/nodes` | None | Lists Swarm Manager & Worker nodes and running task counts. |
| `GET` | `/api/control/services` | None | Lists `shipscale_*` Swarm services and desired/running replicas. |
| `POST` | `/api/control/scale` | `X-Control-Token` | Scales an allowlisted service (`product-service`, `order-service`, `frontend`) between `1` and `10` replicas. |
| `GET` | `/api/control/monitoring` | None | Returns live CloudWatch metrics when `CLOUDWATCH_ENABLED=true`, else `503`. |
| `POST` | `/api/control/monitoring/publish` | `X-Control-Token` | Publishes custom metrics to `ShipScale/Application`. |
