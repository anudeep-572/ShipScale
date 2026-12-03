# ShipScale System Architecture

## 1. High-Level Architecture Diagram

```mermaid
flowchart LR
    User["User / Browser<br/>(DevOps Dashboard)"] -->|HTTP :80| Nginx["Nginx Reverse Proxy<br/>& Load Balancer<br/>(1 Replica)"]

    subgraph Swarm["Docker Swarm Overlay Network (shipscale_overlay)"]
        Nginx -->|"/"| FE["Frontend Dashboard<br/>Nginx + Bootstrap 5 + Chart.js<br/>(2 Replicas)"]
        Nginx -->|"/products, /health/products"| PS["Product Service<br/>Flask + Gunicorn :5001<br/>(3 Replicas, VIP)"]
        Nginx -->|"/orders, /health/orders"| OS["Order Service<br/>Flask + Gunicorn :5002<br/>(2 Replicas, VIP)"]
        Nginx -->|"/api/control/*"| CS["Control Plane Service<br/>Flask + Gunicorn :5003<br/>(Manager-Only, 1 Replica)"]

        OS -->|"REST HTTP + Saga Compensation"| PS
        CS -->|"Unix Socket (Allowlisted SDK)"| Docker["Swarm Manager Engine"]
    end

    PS -->|"PyMySQL :3306"| DB1[("MySQL 8.4 / RDS<br/>shipscale_products")]
    OS -->|"PyMySQL :3306"| DB2[("MySQL 8.4 / RDS<br/>shipscale_orders")]
    CS -.->|"boto3 (IAM Role, Phase 8)"| CW["Amazon CloudWatch<br/>& SNS Alerts"]
```

## 2. Core Design Decisions

- **Microservice Ownership:** `product-service` exclusively owns `shipscale_products`, and `order-service` exclusively owns `shipscale_orders`. Services communicate strictly over REST APIs, preventing tight database coupling.
- **Concurrency & Stock Integrity:** Stock adjustments (`PATCH /products/<id>/stock`) use InnoDB `SELECT ... FOR UPDATE` row locking in MySQL 8.4, and `POST /orders` implements saga-style compensation (restoring reserved stock if order persistence fails).
- **Swarm VIP Load Balancing:** Nginx uses Docker's embedded DNS (`127.0.0.11`, `valid=5s`) and `Connection: close` toward Swarm Virtual IPs so every request distributes cleanly across healthy backend replicas.
- **Secure Control Plane:** The browser never touches `/var/run/docker.sock`. `control-service` runs only on Manager nodes, enforces `X-Control-Token` authentication, restricts scaling to an explicit allowlist (`product-service`, `order-service`, `frontend`), and bounds replicas (`1–10`).
- **Environment Separation:** Local development uses [docker/docker-compose.yml](../docker/docker-compose.yml) with containerized MySQL 8.4, while AWS production uses [swarm/docker-stack.rds.yml](../swarm/docker-stack.rds.yml) backed by Amazon RDS and Swarm secrets.
