# ShipScale Docker Swarm Cluster & Scaling Guide

## 1. Initialize Swarm Cluster (1 Manager + 2 Workers)

On the **Manager EC2/Linux node** (`<MANAGER_PRIVATE_IP>`):
```bash
docker swarm init --advertise-addr <MANAGER_PRIVATE_IP>
```

Docker prints a `docker swarm join --token SWMTKN-... <MANAGER_PRIVATE_IP>:2377` command. Run that command on **Worker Node 1** and **Worker Node 2**.

Verify all 3 nodes from the Manager:
```bash
docker node ls
```

## 2. Create Production Docker Secrets (Never Commit Values)

```bash
printf '%s' '<STRONG_ROOT_PW>' | docker secret create mysql_root_password -
printf '%s' '<STRONG_APP_PW>'  | docker secret create mysql_user_password -
printf '%s' '<STRONG_API_TOKEN>' | docker secret create control_api_token -
```

## 3. Deploy the Stack

```bash
# Using images pushed to Docker Hub:
docker stack deploy -c swarm/docker-stack.yml shipscale

# Or when testing with locally built images on a single-node Swarm:
docker stack deploy --resolve-image never -c swarm/docker-stack.yml shipscale

docker stack services shipscale
```

Initial replicas:
- `shipscale_product-service`: 3 replicas
- `shipscale_order-service`: 2 replicas
- `shipscale_frontend`: 2 replicas
- `shipscale_nginx`: 1 replica (gateway on port 80)
- `shipscale_mysql`: 1 replica (pinned to Manager)
- `shipscale_control-service`: 1 replica (pinned to Manager)

## 4. Horizontal Scaling & Self-Healing Demonstrations

```bash
# Scale up Product Service from 3 (or 2) to 5 replicas
docker service scale shipscale_product-service=5

# Scale down from 5 to 2 replicas
docker service scale shipscale_product-service=2

# Verify self-healing: kill one container and watch Swarm replace it
docker rm -f $(docker ps -q --filter "name=shipscale_product-service" | head -n 1)
docker service ps shipscale_product-service

# Zero-downtime rolling update (start-first, auto-rollback on failure)
docker service update --env-add LOG_LEVEL=DEBUG shipscale_product-service
```
