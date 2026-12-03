# ShipScale AWS EC2 + RDS Deployment Guide

> **Cost & Security Note:** This guide provides explicit manual commands for AWS deployment. Do not commit `.pem` keys, RDS passwords, or Docker Hub tokens to Git.

---

## 1. Architecture Summary

- **Compute:** 3 Ubuntu 24.04 LTS EC2 instances (`t3.small` or `t3.micro` for lab demos) in the same VPC:
  - `shipscale-manager` (Swarm Manager + Nginx Gateway + Control Plane)
  - `shipscale-worker-1` (Swarm Worker)
  - `shipscale-worker-2` (Swarm Worker)
- **Database:** 1 Amazon RDS MySQL 8.4 instance (`db.t4g.micro` / `db.t3.micro`) hosting two logically isolated schemas:
  - `shipscale_products` (owned by `product-service`)
  - `shipscale_orders` (owned by `order-service`)

---

## 2. Create IAM Role for EC2 Instances

1. Open **AWS IAM → Roles → Create role → AWS service → EC2**.
2. Attach the AWS managed policy **`CloudWatchAgentServerPolicy`**.
3. Create and attach an inline policy using [aws/iam-policy-ec2.json](iam-policy-ec2.json) (allows CloudWatch metric queries and custom metrics).
4. Name the role `ShipScaleEC2MonitoringRole` and attach it as the **IAM Instance Profile** for all 3 EC2 instances.

---

## 3. Configure Security Groups

### A. Swarm Nodes Security Group (`shipscale-swarm-sg`)

| Direction | Protocol | Port(s) | Source / Destination | Purpose |
|---|---|---|---|---|
| Inbound | TCP | `80` | `0.0.0.0/0` | Nginx Reverse Proxy & Dashboard |
| Inbound | TCP | `443` | `0.0.0.0/0` | Optional TLS (ALB/Certbot) |
| Inbound | TCP | `22` | `<YOUR_PUBLIC_IP>/32` | SSH Administration |
| Inbound | TCP | `2377` | `shipscale-swarm-sg` (Self) | Swarm Cluster Management |
| Inbound | TCP & UDP | `7946` | `shipscale-swarm-sg` (Self) | Swarm Node Discovery / Gossip |
| Inbound | UDP | `4789` | `shipscale-swarm-sg` (Self) | VXLAN Overlay Network Traffic |
| Outbound | All | All | `0.0.0.0/0` | Docker Hub & apt updates |

### B. RDS Database Security Group (`shipscale-rds-sg`)

| Direction | Protocol | Port(s) | Source | Purpose |
|---|---|---|---|---|
| Inbound | TCP | `3306` | `shipscale-swarm-sg` | MySQL access strictly from Swarm nodes |

Never open port `3306` to `0.0.0.0/0`.

---

## 4. Provision Amazon RDS MySQL 8.4

1. Open **AWS RDS → Create database → Standard create → MySQL (Engine 8.4.x)**.
2. Set DB instance identifier: `shipscale-mysql-rds`.
3. Set master username (e.g., `shipscale_admin`) and a strong password (or AWS Secrets Manager).
4. **Connectivity:** Place in the same VPC as EC2, **Public access: No**, VPC security group: `shipscale-rds-sg`.
5. Wait until status becomes **Available**, then copy the **Endpoint** (`<RDS_ENDPOINT>`).

---

## 5. Launch 3 EC2 Ubuntu Instances & SSH Access

1. Launch 3 EC2 instances (`Ubuntu Server 24.04 LTS`) with `shipscale-swarm-sg` and `ShipScaleEC2MonitoringRole`.
2. Download your key pair (`shipscale-key.pem`) and restrict permissions:
   ```bash
   chmod 400 ~/Downloads/shipscale-key.pem
   ```
3. Connect via SSH:
   ```bash
   ssh -i ~/Downloads/shipscale-key.pem ubuntu@<MANAGER_PUBLIC_IP>
   ```

---

## 6. Install Docker & Initialize Swarm Cluster

Clone the repository onto the **Manager** node (and Workers if needed, or run `aws/setup.sh` on each):

```bash
git clone https://github.com/<YOUR_USER>/ShipScale.git
cd ShipScale
chmod +x aws/setup.sh
```

Run on **all 3 nodes** (`manager`, `worker-1`, `worker-2`):
```bash
./aws/setup.sh install-docker
newgrp docker
```

On the **Manager** node only (pass its private VPC IP, e.g., `172.31.10.10`):
```bash
./aws/setup.sh init-manager <MANAGER_PRIVATE_IP>
```

Copy the printed `docker swarm join --token ... <MANAGER_PRIVATE_IP>:2377` command and run it on **Worker 1** and **Worker 2**:
```bash
./aws/setup.sh join-worker <SWARM_JOIN_TOKEN> <MANAGER_PRIVATE_IP>
```

Verify all 3 nodes from the Manager:
```bash
docker node ls
```

---

## 7. Initialize RDS Schemas & Create Least-Privilege DB User

From the Manager node (inside the same VPC as RDS):
```bash
./aws/setup.sh init-rds <RDS_ENDPOINT> <RDS_MASTER_USER>
```

Optionally create a dedicated `shipscale_user` in RDS restricted to `shipscale_products.*` and `shipscale_orders.*`:
```sql
CREATE USER IF NOT EXISTS 'shipscale_user'@'%' IDENTIFIED BY '<STRONG_APP_DB_PASSWORD>';
GRANT ALL PRIVILEGES ON shipscale_products.* TO 'shipscale_user'@'%';
GRANT ALL PRIVILEGES ON shipscale_orders.* TO 'shipscale_user'@'%';
FLUSH PRIVILEGES;
```

---

## 8. Build & Push Versioned Images to Docker Hub

From your CI runner or build host (never hardcode passwords):
```bash
export DOCKER_HUB_NAMESPACE=<YOUR_DOCKERHUB_USER>
export APP_VERSION=1.0.0

docker login
docker build -t "${DOCKER_HUB_NAMESPACE}/product-service:${APP_VERSION}" ./product-service
docker build -t "${DOCKER_HUB_NAMESPACE}/order-service:${APP_VERSION}" ./order-service
docker build -t "${DOCKER_HUB_NAMESPACE}/frontend:${APP_VERSION}" ./frontend
docker build -t "${DOCKER_HUB_NAMESPACE}/control-service:${APP_VERSION}" ./control-service
docker build -t "${DOCKER_HUB_NAMESPACE}/nginx:${APP_VERSION}" ./nginx

docker push "${DOCKER_HUB_NAMESPACE}/product-service:${APP_VERSION}"
docker push "${DOCKER_HUB_NAMESPACE}/order-service:${APP_VERSION}"
docker push "${DOCKER_HUB_NAMESPACE}/frontend:${APP_VERSION}"
docker push "${DOCKER_HUB_NAMESPACE}/control-service:${APP_VERSION}"
docker push "${DOCKER_HUB_NAMESPACE}/nginx:${APP_VERSION}"
```

---

## 9. Create Swarm Secrets & Deploy Stack to AWS

On the **Swarm Manager**:

```bash
# 1. Create production Docker Swarm secrets
printf '%s' '<STRONG_APP_DB_PASSWORD>' | docker secret create mysql_user_password -
printf '%s' '<STRONG_CONTROL_API_TOKEN>' | docker secret create control_api_token -

# 2. Export deployment variables (keep RDS endpoint out of Git)
export DOCKER_HUB_NAMESPACE=<YOUR_DOCKERHUB_USER>
export APP_VERSION=1.0.0
export RDS_ENDPOINT=<RDS_ENDPOINT>
export RDS_USER=shipscale_user

# 3. Deploy the RDS-backed Swarm stack
docker stack deploy -c swarm/docker-stack.rds.yml shipscale
```

---

## 10. Post-Deployment Verification

```bash
# Check Swarm services and replica placement across all 3 EC2 nodes
docker stack services shipscale
docker service ps shipscale_product-service

# Verify Nginx gateway and backend RDS connectivity
curl -i "http://<MANAGER_PUBLIC_IP>/health"
curl -s "http://<MANAGER_PUBLIC_IP>/health/products"
curl -s "http://<MANAGER_PUBLIC_IP>/health/orders?deep=true"
```

Open `http://<MANAGER_PUBLIC_IP>/` in your browser to access the ShipScale Dashboard. In **Settings**, enter your `Control Plane API Token` to enable live Swarm scaling from the **Scaling** tab.
