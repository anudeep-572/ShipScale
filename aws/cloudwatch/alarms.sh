#!/usr/bin/env bash
# =============================================================================
# ShipScale Amazon CloudWatch Dashboard & Alarms Provisioning Script
# Requires AWS CLI v2 configured with permissions to manage CloudWatch & SNS.
# Run explicitly by the user; never creates paid AWS resources automatically.
#
# Usage:
#   ./aws/cloudwatch/alarms.sh \
#     --instance-id i-0123456789abcdef0 \
#     --region us-east-1 \
#     [--sns-topic-arn arn:aws:sns:us-east-1:123456789012:shipscale-alerts]
# =============================================================================

set -euo pipefail

INSTANCE_ID=""
AWS_REGION="${AWS_REGION:-us-east-1}"
SNS_TOPIC_ARN=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --instance-id)
      INSTANCE_ID="${2:-}"
      shift 2
      ;;
    --region)
      AWS_REGION="${2:-}"
      shift 2
      ;;
    --sns-topic-arn)
      SNS_TOPIC_ARN="${2:-}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1"
      exit 1
      ;;
  esac
done

if [[ -z "${INSTANCE_ID}" ]]; then
  echo "Usage: $0 --instance-id <EC2_INSTANCE_ID> [--region <AWS_REGION>] [--sns-topic-arn <SNS_ARN>]"
  exit 1
fi

ALARM_ACTION_ARGS=()
if [[ -n "${SNS_TOPIC_ARN}" ]]; then
  ALARM_ACTION_ARGS=(--alarm-actions "${SNS_TOPIC_ARN}" --ok-actions "${SNS_TOPIC_ARN}")
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "[ShipScale] Creating/updating CloudWatch Dashboard 'ShipScale-Cluster-Observability'..."
DASHBOARD_BODY="$(sed -e "s/\${AWS_REGION}/${AWS_REGION}/g" -e "s/\${EC2_INSTANCE_ID}/${INSTANCE_ID}/g" "${SCRIPT_DIR}/dashboard.json")"
aws cloudwatch put-dashboard \
  --region "${AWS_REGION}" \
  --dashboard-name "ShipScale-Cluster-Observability" \
  --dashboard-body "${DASHBOARD_BODY}"

echo "[ShipScale] Creating CPU Utilization alarm (> 80% for 2 consecutive 1-min periods)..."
aws cloudwatch put-metric-alarm \
  --region "${AWS_REGION}" \
  --alarm-name "ShipScale-High-CPU-${INSTANCE_ID}" \
  --alarm-description "Alert when EC2 CPU utilization exceeds 80%" \
  --namespace "AWS/EC2" \
  --metric-name "CPUUtilization" \
  --dimensions "Name=InstanceId,Value=${INSTANCE_ID}" \
  --statistic Average \
  --period 60 \
  --evaluation-periods 2 \
  --threshold 80 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  "${ALARM_ACTION_ARGS[@]}"

echo "[ShipScale] Creating Memory Utilization alarm (> 85% via CloudWatch Agent)..."
aws cloudwatch put-metric-alarm \
  --region "${AWS_REGION}" \
  --alarm-name "ShipScale-High-Memory-${INSTANCE_ID}" \
  --alarm-description "Alert when host memory usage exceeds 85%" \
  --namespace "ShipScale/EC2" \
  --metric-name "mem_used_percent" \
  --dimensions "Name=InstanceId,Value=${INSTANCE_ID}" \
  --statistic Average \
  --period 60 \
  --evaluation-periods 2 \
  --threshold 85 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data missing \
  "${ALARM_ACTION_ARGS[@]}"

echo "[ShipScale] Creating Disk Utilization alarm (> 85% on /)..."
aws cloudwatch put-metric-alarm \
  --region "${AWS_REGION}" \
  --alarm-name "ShipScale-High-Disk-${INSTANCE_ID}" \
  --alarm-description "Alert when root filesystem usage exceeds 85%" \
  --namespace "ShipScale/EC2" \
  --metric-name "disk_used_percent" \
  --dimensions "Name=InstanceId,Value=${INSTANCE_ID}" "Name=path,Value=/" \
  --statistic Average \
  --period 60 \
  --evaluation-periods 2 \
  --threshold 85 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data missing \
  "${ALARM_ACTION_ARGS[@]}"

echo "[ShipScale] Creating EC2 StatusCheckFailed alarm..."
aws cloudwatch put-metric-alarm \
  --region "${AWS_REGION}" \
  --alarm-name "ShipScale-StatusCheckFailed-${INSTANCE_ID}" \
  --alarm-description "Alert immediately when EC2 system or instance status check fails" \
  --namespace "AWS/EC2" \
  --metric-name "StatusCheckFailed" \
  --dimensions "Name=InstanceId,Value=${INSTANCE_ID}" \
  --statistic Maximum \
  --period 60 \
  --evaluation-periods 1 \
  --threshold 0 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data breaching \
  "${ALARM_ACTION_ARGS[@]}"

echo "[ShipScale] CloudWatch dashboard and 4 alarms configured for ${INSTANCE_ID} in ${AWS_REGION}."

