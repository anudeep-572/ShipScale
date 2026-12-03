# ShipScale Testing & Verification Guide

Commands to verify all 10 required system capabilities.

---

## 1 & 2 & 3. Product CRUD, Order CRUD, and Microservice Communication (Unit + Integration Tests)

```powershell
# Product Service tests (CRUD, validation, stock locking, MySQL serialization)
cd product-service; .\.venv\Scripts\pytest -v; cd ..

# Order Service tests (CRUD, stock deduction/restoration, 503 handling, live HTTP integration)
cd order-service; .\.venv\Scripts\pytest -v; cd ..

# Control Service tests (token auth, allowlist, bounds, CloudWatch mocked client)
cd control-service; .\.venv\Scripts\pytest -v; cd ..
```

---

## 4 & 5. Database Connectivity & Docker Containerization

```powershell
Copy-Item .env.example .env
# Edit .env to set MYSQL_ROOT_PASSWORD and MYSQL_PASSWORD
docker compose --env-file .env -f docker/docker-compose.yml up -d --build --wait
docker compose --env-file .env -f docker/docker-compose.yml ps

# Verify MySQL connectivity from both services
curl.exe -s http://localhost/health/products
curl.exe -s "http://localhost/health/orders?deep=true"
```

---

## 6 & 7 & 8. Docker Swarm Scaling, Nginx Load Balancing & Failure Recovery

```powershell
# Initialize Swarm & create secrets (use printf in Linux/WSL or Python in PowerShell to avoid CRLF)
docker swarm init
python -c "import subprocess; [subprocess.run(['docker','secret','create',k,'-'], input=v.encode(), check=True) for k,v in [('mysql_root_password','demo_root_pw'),('mysql_user_password','demo_user_pw'),('control_api_token','demo_ctrl_tok')]]"

# Deploy 6-service Swarm stack
docker stack deploy --resolve-image never -c swarm/docker-stack.yml shipscale
docker stack services shipscale

# 6. Scale Product Service 3 -> 5 -> 2
docker service scale shipscale_product-service=5
docker service ps shipscale_product-service
docker service scale shipscale_product-service=2

# 7. Prove Nginx load balancing across replicas
1..9 | ForEach-Object { (Invoke-WebRequest http://localhost/health/products -UseBasicParsing).Headers["X-Service-Instance"] }

# 8. Simulate container crash & watch Swarm auto-replace
$victim = docker ps -q --filter "name=shipscale_product-service" | Select-Object -First 1
docker rm -f $victim
Start-Sleep -Seconds 10
docker service ls --filter "name=shipscale_product-service"
```

---

## 9. Jenkins CI/CD Deployment

1. Configure credentials (`dockerhub-credentials`, `swarm-ssh-key`, `shipscale-rds-endpoint`, `shipscale-rds-user`) per [jenkins/jenkins-setup.md](../jenkins/jenkins-setup.md).
2. Trigger **Build with Parameters** in Jenkins and verify all 9 stages pass through `9. Verify deployment`.
3. To test automatic rollback, temporarily introduce a failing health check or invalid command in Stage 9 and confirm `post { failure }` rolls back services.

---

## 10. Amazon CloudWatch Monitoring

```bash
# On AWS EC2 with ShipScaleEC2MonitoringRole attached:
sudo /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a status
./aws/cloudwatch/alarms.sh --instance-id <EC2_INSTANCE_ID> --region us-east-1
aws cloudwatch describe-alarms --alarm-name-prefix ShipScale- --region us-east-1
```
