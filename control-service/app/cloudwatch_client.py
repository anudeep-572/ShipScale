"""Amazon CloudWatch client for fetching EC2/Agent metrics and publishing custom app metrics."""

from datetime import datetime, timedelta, timezone
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError


class CloudWatchUnavailableError(Exception):
    """Raised when AWS CloudWatch is unreachable, misconfigured, or missing IAM credentials."""


class CloudWatchClient:
    """Thin wrapper over boto3 CloudWatch APIs (never fabricates metrics)."""

    def __init__(
        self,
        region: str = "us-east-1",
        ec2_namespace: str = "ShipScale/EC2",
        app_namespace: str = "ShipScale/Application",
        instance_id: str = "",
        boto_client: Any = None,
    ) -> None:
        self.region = region
        self.ec2_namespace = ec2_namespace
        self.app_namespace = app_namespace
        self.instance_id = instance_id
        self._client = boto_client

    def _get_client(self):
        if self._client is not None:
            return self._client
        return boto3.client("cloudwatch", region_name=self.region)

    def fetch_instance_metrics(self, minutes: int = 15) -> dict[str, Any]:
        """Query real EC2 CPU, memory, disk, and network metrics from CloudWatch."""
        if not self.instance_id:
            raise CloudWatchUnavailableError(
                "EC2_INSTANCE_ID is not set; cannot query CloudWatch instance metrics."
            )

        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(minutes=minutes)

        queries = [
            {
                "Id": "cpu",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/EC2",
                        "MetricName": "CPUUtilization",
                        "Dimensions": [{"Name": "InstanceId", "Value": self.instance_id}],
                    },
                    "Period": 60,
                    "Stat": "Average",
                },
            },
            {
                "Id": "mem",
                "MetricStat": {
                    "Metric": {
                        "Namespace": self.ec2_namespace,
                        "MetricName": "mem_used_percent",
                        "Dimensions": [{"Name": "InstanceId", "Value": self.instance_id}],
                    },
                    "Period": 60,
                    "Stat": "Average",
                },
            },
            {
                "Id": "disk",
                "MetricStat": {
                    "Metric": {
                        "Namespace": self.ec2_namespace,
                        "MetricName": "disk_used_percent",
                        "Dimensions": [
                            {"Name": "InstanceId", "Value": self.instance_id},
                            {"Name": "device", "Value": "nvme0n1p1"},
                            {"Name": "fstype", "Value": "ext4"},
                            {"Name": "path", "Value": "/"},
                        ],
                    },
                    "Period": 60,
                    "Stat": "Average",
                },
            },
            {
                "Id": "net_in",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/EC2",
                        "MetricName": "NetworkIn",
                        "Dimensions": [{"Name": "InstanceId", "Value": self.instance_id}],
                    },
                    "Period": 60,
                    "Stat": "Sum",
                },
            },
            {
                "Id": "net_out",
                "MetricStat": {
                    "Metric": {
                        "Namespace": "AWS/EC2",
                        "MetricName": "NetworkOut",
                        "Dimensions": [{"Name": "InstanceId", "Value": self.instance_id}],
                    },
                    "Period": 60,
                    "Stat": "Sum",
                },
            },
        ]

        try:
            response = self._get_client().get_metric_data(
                MetricDataQueries=queries,
                StartTime=start_time,
                EndTime=end_time,
                ScanBy="TimestampAscending",
            )
        except (BotoCoreError, ClientError) as exc:
            raise CloudWatchUnavailableError(f"CloudWatch API error: {exc}") from exc

        results_by_id = {item["Id"]: item for item in response.get("MetricDataResults", [])}

        def latest_val(metric_id: str) -> float | None:
            vals = results_by_id.get(metric_id, {}).get("Values") or []
            return round(float(vals[-1]), 2) if vals else None

        cpu_vals = results_by_id.get("cpu", {}).get("Values") or []
        cpu_ts = results_by_id.get("cpu", {}).get("Timestamps") or []
        mem_vals = results_by_id.get("mem", {}).get("Values") or []

        series = []
        for idx, ts in enumerate(cpu_ts):
            label = ts.strftime("%H:%M") if hasattr(ts, "strftime") else str(ts)
            series.append(
                {
                    "label": label,
                    "cpu": round(float(cpu_vals[idx]), 2) if idx < len(cpu_vals) else None,
                    "memory": round(float(mem_vals[idx]), 2) if idx < len(mem_vals) else None,
                }
            )

        net_in = latest_val("net_in")
        net_out = latest_val("net_out")
        if net_in is not None or net_out is not None:
            net_summary = f"In {(net_in or 0) / 1024:.1f} KB / Out {(net_out or 0) / 1024:.1f} KB"
        else:
            net_summary = "No datapoints yet"

        return {
            "configured": True,
            "region": self.region,
            "instance_id": self.instance_id,
            "cpu_percent": latest_val("cpu"),
            "memory_percent": latest_val("mem"),
            "disk_percent": latest_val("disk"),
            "network_summary": net_summary,
            "series": series,
        }

    def publish_application_metrics(
        self,
        healthy_services: int,
        avg_latency_ms: float,
        error_count: int,
        stack_name: str = "shipscale",
    ) -> None:
        """Publish custom application health metrics to CloudWatch."""
        metric_data = [
            {
                "MetricName": "ServicesHealthyCount",
                "Dimensions": [{"Name": "Stack", "Value": stack_name}],
                "Value": float(healthy_services),
                "Unit": "Count",
            },
            {
                "MetricName": "ApiAvgLatencyMs",
                "Dimensions": [{"Name": "Stack", "Value": stack_name}],
                "Value": float(avg_latency_ms),
                "Unit": "Milliseconds",
            },
            {
                "MetricName": "ApiErrorCount",
                "Dimensions": [{"Name": "Stack", "Value": stack_name}],
                "Value": float(error_count),
                "Unit": "Count",
            },
        ]
        try:
            self._get_client().put_metric_data(
                Namespace=self.app_namespace,
                MetricData=metric_data,
            )
        except (BotoCoreError, ClientError) as exc:
            raise CloudWatchUnavailableError(f"Failed to publish custom metrics: {exc}") from exc
