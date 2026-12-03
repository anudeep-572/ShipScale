# ShipScale — Containerized Microservice Deployment, Scaling & Load-Balancing Platform

ShipScale is an end-to-end DevOps platform that builds, containerizes, orchestrates, load-balances, monitors, and automates independent Python microservices across local Docker environments and AWS EC2/RDS clusters.

---

## 1. Problem Statement

Monolithic deployments couple unrelated business domains, force full-application restarts on minor updates, and cannot scale hot endpoints independently. Even when split into microservices, teams frequently struggle with database ownership boundaries, cross-container service discovery, zero-downtime rolling updates, secure replica scaling from a UI without exposing the Docker socket, and automated CI/CD rollbacks.

## 2. Objectives

- Build two independent Flask/Gunicorn REST microservices (**Product Service** and **Order Service**) communicating strictly over HTTP with separate MySQL 8.4 schemas.
- Provide a dark DevOps control-plane dashboard (**Frontend**) with live service telemetry, CRUD workflows, Swarm inspection, and honest monitoring states.
- Containerize every component with minimal images, non-root execution, health checks, and Docker Compose for local development.
- Orchestrate multi-replica scaling, overlay networking, self-healing, and rolling updates using **Docker Swarm** (1 Manager + 2 Workers) and **Nginx** VIP load balancing.
- Automate testing, versioned Docker Hub builds, Swarm deployment, and rollback using **Jenkins**, and monitor EC2/application health with **Amazon CloudWatch**.

---

## 3. Technology Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.12+, Flask 3.1, Gunicorn 23, PyMySQL, Requests, Docker SDK, Boto3 |
| **Frontend** | HTML5, CSS3, Bootstrap 5.3, Chart.js 4.4, Modular ES6 JavaScript |
| **Database** | MySQL 8.4 (Docker locally), Amazon RDS MySQL 8.4 (AWS production) |
| **Containers & Orchestration** | Docker, Docker Compose, Docker Swarm, Docker Hub, Nginx 1.27 Alpine |
| **Cloud & Monitoring** | AWS EC2 (Ubuntu), AWS RDS, AWS IAM, Amazon CloudWatch, CloudWatch Agent, SNS |
| **CI/CD** | Jenkins Declarative Pipeline (`Jenkinsfile`), GitHub Webhooks |

---

## 4. System Architecture

```mermaid
flowchart TB
    Client["Browser / API Client"] -->|HTTP :80| Nginx["Nginx Reverse Proxy & Load Balancer<br/>(1 Replica, 127.0.0.11 DNS + VIP)"]

    subgraph Cluster["Docker Swarm Overlay Network (shipscale_overlay)"]
        Nginx -->|"/"| FE["Frontend Dashboard (2 Replicas)"]
        Nginx -->|"/products, /health/products"| PS["Product Service :5001 (3 Replicas)"]
        Nginx -->|"/orders, /health/orders"| OS["Order Service :5002 (2 Replicas)"]
        Nginx -->|"/api/control/*"| CS["Control Plane :5003 (Manager-Only, 1 Replica)"]

        OS -->|"REST API Validation & Stock Reserve"| PS
        CS -->|"Allowlisted Docker Engine API"| SwarmMgr["Swarm Manager Socket"]
    end

    PS -->|"Parameterized SQL"| PDB[("MySQL 8.4 / RDS<br/>shipscale_products")]
    OS -->|"Parameterized SQL"| ODB[("MySQL 8.4 / RDS<br/>shipscale_orders")]
    CS -.->|"boto3 (IAM Role)"| CW["Amazon CloudWatch & Alarms"]
```

See [docs/architecture.md](docs/architecture.md) for deeper design notes.

---

## 5. Folder Structure

```text
ShipScale/
├── aws/
│   ├── cloudwatch/
│   │   ├── alarms.sh
│   │   ├── cloudwatch-agent-config.json
│   │   ├── dashboard.json
│   │   └── monitoring-guide.md
│   ├── deployment-guide.md
│   ├── iam-policy-ec2.json
│   └── setup.sh
├── control-service/
│   ├── app/
│   ├── tests/
│   ├── config.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── wsgi.py
├── database/
│   ├── 03-grant-privileges.sql
│   ├── order-schema.sql
│   └── product-schema.sql
├── docker/
│   └── docker-compose.yml
├── docs/
│   ├── api-documentation.md
│   ├── architecture.md
│   └── testing-guide.md
├── frontend/
│   ├── css/dashboard.css
│   ├── js/{api.js,app.js,charts.js}
│   ├── Dockerfile
│   └── index.html
├── jenkins/
│   ├── Jenkinsfile
│   └── jenkins-setup.md
├── nginx/
│   ├── Dockerfile
│   └── nginx.conf
├── order-service/
│   ├── app/
│   ├── tests/
│   ├── config.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── wsgi.py
├── product-service/
│   ├── app/
│   ├── tests/
│   ├── config.py
│   ├── Dockerfile
│   ├── requirements.txt
│   └── wsgi.py
├── swarm/
│   ├── docker-stack.rds.yml
│   ├── docker-stack.yml
│   └── swarm-guide.md
├── .dockerignore
├── .env.example
├── .gitignore
└── README.md
```

---

## 6. Installation & Local Development

### Prerequisites
- Python 3.12+, Git, Docker Engine 24+ (with Docker Compose v2 & Swarm mode)

### Standalone Python Virtual Environments
```powershell
python -m venv product-service\.venv; product-service\.venv\Scripts\pip install -r product-service\requirements.txt
python -m venv order-service\.venv;   order-service\.venv\Scripts\pip install -r order-service\requirements.txt
python -m venv control-service\.venv; control-service\.venv\Scripts\pip install -r control-service\requirements.txt
```

Run services locally (in-memory mode by default, or set `STORAGE_BACKEND=mysql`):
```powershell
# Terminal 1: Product Service (:5001)
cd product-service; .\.venv\Scripts\python.exe wsgi.py

# Terminal 2: Order Service (:5002)
cd order-service; .\.venv\Scripts\python.exe wsgi.py

# Terminal 3: Dashboard (:8080)
cd frontend; python -m http.server 8080
```

---

## 7. Docker Compose Setup

```powershell
Copy-Item .env.example .env
# Edit .env and set MYSQL_ROOT_PASSWORD and MYSQL_PASSWORD
docker compose --env-file .env -f docker/docker-compose.yml up -d --build --wait
docker compose --env-file .env -f docker/docker-compose.yml ps
```

Access via Nginx gateway at `http://localhost` (or direct services at `:5001`, `:5002`, `:8080`).

---

## 8. Docker Swarm Setup & Scaling

```powershell
docker swarm init
python -c "import subprocess; [subprocess.run(['docker','secret','create',k,'-'], input=v.encode(), check=True) for k,v in [('mysql_root_password','strong_root_pw'),('mysql_user_password','strong_user_pw'),('control_api_token','strong_ctrl_tok')]]"

docker stack deploy --resolve-image never -c swarm/docker-stack.yml shipscale
docker stack services shipscale

# Scale Product Service horizontally
docker service scale shipscale_product-service=5
docker service scale shipscale_product-service=2
```

Full multi-node Swarm instructions: [swarm/swarm-guide.md](swarm/swarm-guide.md).

---

## 9. AWS Deployment, Jenkins CI/CD & CloudWatch

- **AWS EC2 + RDS Deployment:** Follow [aws/deployment-guide.md](aws/deployment-guide.md), [aws/setup.sh](aws/setup.sh), and [swarm/docker-stack.rds.yml](swarm/docker-stack.rds.yml).
- **Jenkins Pipeline:** Configure credentials and GitHub webhook per [jenkins/jenkins-setup.md](jenkins/jenkins-setup.md) using [jenkins/Jenkinsfile](jenkins/Jenkinsfile).
- **CloudWatch Monitoring:** Configure the CloudWatch Agent, dashboard, and alarms using [aws/cloudwatch/monitoring-guide.md](aws/cloudwatch/monitoring-guide.md) and [aws/cloudwatch/alarms.sh](aws/cloudwatch/alarms.sh).

---

## 10. API Documentation & Testing

- **Full API Reference:** [docs/api-documentation.md](docs/api-documentation.md)
- **Full 10-Point Verification Guide:** [docs/testing-guide.md](docs/testing-guide.md)

Quick test suite execution:
```powershell
cd product-service; .\.venv\Scripts\pytest -v; cd ..
cd order-service;   .\.venv\Scripts\pytest -v; cd ..
cd control-service; .\.venv\Scripts\pytest -v; cd ..
```

---

## 11. Screenshots Checklist (For Demo & Viva Presentation)

Capture and include screenshots from your running cluster in your presentation deck:
- [ ] Dashboard **Overview** (`http://<HOST>/#overview`) showing live KPIs, traffic chart, and honest CloudWatch status
- [ ] **Products** & **Orders** CRUD workflows showing automatic stock deduction and cancellation restore
- [ ] **Services → Probe 5x** showing distinct `X-Service-Instance` container IDs behind Nginx
- [ ] **Infrastructure** & **Scaling** views executing `3 → 5 → 2` replica changes
- [ ] **Jenkins** 9-stage green pipeline run & **AWS CloudWatch** `ShipScale-Cluster-Observability` dashboard

---

## 12. Future Enhancements

- Add HTTPS/TLS termination via AWS Application Load Balancer (ACM certificates) or Let's Encrypt on Nginx.
- Introduce Redis caching or an asynchronous message broker (RabbitMQ/SQS) for order events.
- Add Prometheus + Grafana exporters alongside CloudWatch for hybrid container-level metrics.
- Provision EC2/RDS/VPC infrastructure declaratively using Terraform.
