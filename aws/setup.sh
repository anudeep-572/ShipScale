#!/usr/bin/env bash
# =============================================================================
# ShipScale Ubuntu EC2 Node Bootstrap & Swarm Setup Script
# Run explicitly on EC2 Ubuntu 22.04 / 24.04 nodes after SSH login.
# Does NOT provision paid AWS resources automatically.
#
# Usage:
#   ./aws/setup.sh install-docker
#   ./aws/setup.sh init-manager <MANAGER_PRIVATE_IP>
#   ./aws/setup.sh join-worker  <SWARM_JOIN_TOKEN> <MANAGER_PRIVATE_IP>
#   ./aws/setup.sh init-rds     <RDS_ENDPOINT> <RDS_MASTER_USER>
# =============================================================================

set -euo pipefail

usage() {
  cat <<'EOF'
ShipScale EC2 Setup Helper
Commands:
  install-docker                         Install Docker Engine, Compose plugin, and MySQL client
  init-manager <MANAGER_PRIVATE_IP>      Initialize Docker Swarm manager on this EC2 instance
  join-worker  <TOKEN> <MANAGER_IP>      Join this EC2 instance as a Swarm worker node
  init-rds     <RDS_ENDPOINT> <ADMIN>    Apply product-schema.sql and order-schema.sql to AWS RDS
EOF
  exit 1
}

cmd_install_docker() {
  echo "[ShipScale] Updating apt packages and installing prerequisites..."
  sudo apt-get update -y
  sudo apt-get install -y ca-certificates curl gnupg lsb-release mysql-client

  sudo install -m 0755 -d /etc/apt/keyrings
  if [[ ! -f /etc/apt/keyrings/docker.asc ]]; then
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo tee /etc/apt/keyrings/docker.asc >/dev/null
    sudo chmod a+r /etc/apt/keyrings/docker.asc
  fi

  local codename
  codename="$(. /etc/os-release && echo "${VERSION_CODENAME}")"
  echo \
    "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${codename} stable" | \
    sudo tee /etc/apt/sources.list.d/docker.list >/dev/null

  sudo apt-get update -y
  sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

  sudo systemctl enable --now docker
  sudo usermod -aG docker "${USER}" || true

  echo "[ShipScale] Docker installed: $(docker --version)"
  echo "[ShipScale] NOTE: Re-login or run 'newgrp docker' so your shell picks up docker group membership."
}

cmd_init_manager() {
  local advertise_ip="${1:-}"
  [[ -n "${advertise_ip}" ]] || usage

  if [[ "$(docker info --format '{{.Swarm.LocalNodeState}}')" == "active" ]]; then
    echo "[ShipScale] Swarm is already active on this node."
  else
    docker swarm init --advertise-addr "${advertise_ip}"
  fi

  echo ""
  echo "[ShipScale] Run the following command on BOTH Worker EC2 nodes:"
  docker swarm join-token worker | grep "docker swarm join"
}

cmd_join_worker() {
  local token="${1:-}"
  local manager_ip="${2:-}"
  [[ -n "${token}" && -n "${manager_ip}" ]] || usage

  docker swarm join --token "${token}" "${manager_ip}:2377"
  echo "[ShipScale] Worker node successfully joined Swarm manager ${manager_ip}."
}

cmd_init_rds() {
  local rds_endpoint="${1:-}"
  local admin_user="${2:-}"
  [[ -n "${rds_endpoint}" && -n "${admin_user}" ]] || usage

  local script_dir repo_root
  script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  repo_root="$(cd "${script_dir}/.." && pwd)"

  echo "[ShipScale] Enter RDS password for user '${admin_user}' when prompted."
  read -r -s -p "RDS Password: " rds_pass
  echo ""

  MYSQL_PWD="${rds_pass}" mysql -h "${rds_endpoint}" -P 3306 -u "${admin_user}" < "${repo_root}/database/product-schema.sql"
  MYSQL_PWD="${rds_pass}" mysql -h "${rds_endpoint}" -P 3306 -u "${admin_user}" < "${repo_root}/database/order-schema.sql"
  unset rds_pass

  echo "[ShipScale] RDS schemas (shipscale_products & shipscale_orders) initialized successfully."
}

main() {
  local subcommand="${1:-}"
  case "${subcommand}" in
    install-docker)
      cmd_install_docker
      ;;
    init-manager)
      shift
      cmd_init_manager "$@"
      ;;
    join-worker)
      shift
      cmd_join_worker "$@"
      ;;
    init-rds)
      shift
      cmd_init_rds "$@"
      ;;
    *)
      usage
      ;;
  esac
}

main "$@"
