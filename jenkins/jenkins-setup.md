# ShipScale Jenkins CI/CD Pipeline Setup Guide

## 1. Required Jenkins Plugins

Install the following plugins from **Manage Jenkins → Plugins**:
- `Pipeline`
- `Git` & `GitHub`
- `Docker Pipeline`
- `Credentials Binding`
- `SSH Agent`
- `JUnit` (for `reports/*.xml` test publishing)
- `Timestamper`

Also ensure the Jenkins agent user is in the `docker` group (`sudo usermod -aG docker jenkins`) and has `python3`, `python3-venv`, `git`, and `curl` installed.

---

## 2. Jenkins Credentials Configuration

Never hardcode secrets in [Jenkinsfile](Jenkinsfile). Create these credentials in **Manage Jenkins → Credentials → System → Global credentials**:

| Credential ID | Kind | Value |
|---|---|---|
| `dockerhub-credentials` | Username with password | Docker Hub username & Personal Access Token (PAT) |
| `swarm-ssh-key` | SSH Username with private key | `ubuntu` + EC2 `.pem` private key (required when Jenkins deploys remotely) |
| `shipscale-rds-endpoint` | Secret text | Amazon RDS endpoint (`shipscale-mysql-rds.xxxx.rds.amazonaws.com`) or `mysql` for local Swarm |
| `shipscale-rds-user` | Secret text | Database username (`shipscale_user`) |

---

## 3. GitHub Webhook & Pipeline Job Setup

1. Create a **Pipeline** job (`shipscale-pipeline`) in Jenkins.
2. Under **Build Triggers**, enable **GitHub hook trigger for GITScm polling**.
3. Under **Pipeline → Definition**, select **Pipeline script from SCM → Git**, point to your GitHub repo URL, and set **Script Path** to `jenkins/Jenkinsfile`.
4. In GitHub repository **Settings → Webhooks → Add webhook**:
   - **Payload URL:** `http://<JENKINS_PUBLIC_IP>:8080/github-webhook/`
   - **Content type:** `application/json`
   - **Events:** Just the `push` event.

---

## 4. Pipeline Stages & Rollback Behavior

1. **Checkout:** Pulls commit and generates version tag `1.0.<BUILD_NUMBER>-<GIT_SHORT>`.
2. **Install dependencies:** Creates isolated `.venv` environments for all 3 Python services.
3. **Run tests:** Runs `pytest` across `product-service`, `order-service`, and `control-service` and publishes JUnit XML reports.
4. **Build images (Stages 4–6):** Builds all 5 versioned Docker images (`product-service`, `order-service`, `frontend`, `control-service`, `nginx`).
5. **Push images:** Authenticates via `dockerhub-credentials` and pushes immutable build tags + `latest`.
6. **Deploy to Swarm:** Runs `docker stack deploy --with-registry-auth` against `swarm/docker-stack.rds.yml` (or `swarm/docker-stack.yml`).
7. **Verify deployment:** Polls `/health`, `/health/products`, `/health/orders?deep=true`, `/products`, and `/orders` through Nginx.
8. **Automatic Rollback:** If any deployment or verification step fails, `post { failure }` executes `docker service rollback` across all services.
