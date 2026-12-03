# ShipScale Amazon CloudWatch Monitoring Guide

## 1. Why CloudWatch Agent Is Needed

By default, EC2 hypervisor monitoring publishes **CPU (`CPUUtilization`)**, **Network (`NetworkIn`, `NetworkOut`)**, and **Instance Status (`StatusCheckFailed`)** to `AWS/EC2`—it does **not** have visibility inside the guest OS for **RAM usage (`mem_used_percent`)** or **root disk usage (`disk_used_percent`)**.

Installing the **Amazon CloudWatch Agent** on each Ubuntu EC2 node using [cloudwatch-agent-config.json](cloudwatch-agent-config.json) publishes guest-OS memory, disk, CPU, and syslog streams to the `ShipScale/EC2` namespace.

---

## 2. Install & Start CloudWatch Agent on Ubuntu EC2

Ensure the EC2 instance has `ShipScaleEC2MonitoringRole` attached (`CloudWatchAgentServerPolicy` + [../iam-policy-ec2.json](../iam-policy-ec2.json)), then run on each node:

```bash
# Download and install Amazon CloudWatch Agent (Ubuntu x86_64)
wget -q https://amazoncloudwatch-agent.s3.amazonaws.com/ubuntu/amd64/latest/amazon-cloudwatch-agent.deb
sudo dpkg -i -E ./amazon-cloudwatch-agent.deb
rm -f ./amazon-cloudwatch-agent.deb

# Copy ShipScale agent configuration and start the service
sudo cp aws/cloudwatch/cloudwatch-agent-config.json /opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json
sudo /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl \
  -a fetch-config -m ec2 -s \
  -c file:/opt/aws/amazon-cloudwatch-agent/etc/amazon-cloudwatch-agent.json

# Verify agent status
sudo /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a status
```

---

## 3. Optional SNS Topic for Email Notifications

```bash
aws sns create-topic --name shipscale-alerts --region us-east-1
aws sns subscribe \
  --topic-arn arn:aws:sns:us-east-1:<ACCOUNT_ID>:shipscale-alerts \
  --protocol email \
  --notification-email <YOUR_EMAIL>
```
Confirm the subscription link sent to your email before creating alarms.

---

## 4. Deploy CloudWatch Dashboard & Alarms

```bash
chmod +x aws/cloudwatch/alarms.sh
./aws/cloudwatch/alarms.sh \
  --instance-id <MANAGER_EC2_INSTANCE_ID> \
  --region us-east-1 \
  --sns-topic-arn arn:aws:sns:us-east-1:<ACCOUNT_ID>:shipscale-alerts
```

This creates:
- Dashboard: `ShipScale-Cluster-Observability` ([dashboard.json](dashboard.json))
- Alarms: `ShipScale-High-CPU-*` (> 80%), `ShipScale-High-Memory-*` (> 85%), `ShipScale-High-Disk-*` (> 85%), and `ShipScale-StatusCheckFailed-*` (> 0).

---

## 5. Enable Live CloudWatch Streaming in the ShipScale Dashboard

When deploying [../../swarm/docker-stack.rds.yml](../../swarm/docker-stack.rds.yml) on EC2, export:

```bash
export CLOUDWATCH_ENABLED=true
export AWS_REGION=us-east-1
export EC2_INSTANCE_ID=<MANAGER_EC2_INSTANCE_ID>
```

`control-service` (`GET /api/control/monitoring`) uses `boto3` and the EC2 instance's IAM role to fetch real `CPUUtilization`, `mem_used_percent`, `disk_used_percent`, and `NetworkIn`/`NetworkOut` datapoints. When `CLOUDWATCH_ENABLED=false` (local development), `control-service` returns `503` so the dashboard cleanly displays **CloudWatch Telemetry Unavailable** without fabricating data.

You can also publish custom application metrics (`ShipScale/Application`: `ServicesHealthyCount`, `ApiAvgLatencyMs`, `ApiErrorCount`) by sending a `POST /api/control/monitoring/publish` payload from a cron/monitor job or Swarm manager timer.
