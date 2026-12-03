/**
 * ShipScale Chart.js Manager
 * Renders live API telemetry and keeps unconfigured AWS charts cleanly separated.
 */

const CHART_COLORS = {
  yellow: "#FACC15",
  yellowSoft: "rgba(250, 204, 21, 0.16)",
  green: "#22C55E",
  greenSoft: "rgba(34, 197, 94, 0.16)",
  blue: "#38BDF8",
  blueSoft: "rgba(56, 189, 248, 0.16)",
  red: "#EF4444",
  grid: "#232732",
  tick: "#9CA3AF",
};

function baseChartOptions() {
  return {
    responsive: true,
    maintainAspectRatio: false,
    animation: { duration: 220 },
    plugins: {
      legend: {
        labels: {
          color: CHART_COLORS.tick,
          boxWidth: 10,
          boxHeight: 10,
          font: { family: "'Plus Jakarta Sans', sans-serif", size: 11 },
        },
      },
      tooltip: {
        backgroundColor: "#181B22",
        borderColor: "#323846",
        borderWidth: 1,
        titleColor: "#F3F4F6",
        bodyColor: "#F3F4F6",
      },
    },
    scales: {
      x: {
        grid: { color: CHART_COLORS.grid },
        ticks: { color: CHART_COLORS.tick, font: { family: "'JetBrains Mono', monospace", size: 10 } },
      },
      y: {
        beginAtZero: true,
        grid: { color: CHART_COLORS.grid },
        ticks: { color: CHART_COLORS.tick, font: { family: "'JetBrains Mono', monospace", size: 10 } },
      },
    },
  };
}

export class DashboardCharts {
  constructor() {
    this.trafficChart = null;
    this.distributionChart = null;
    this.latencyChart = null;
    this.cpuChart = null;
    this.memChart = null;
    this.maxPoints = 14;
  }

  initAll() {
    if (typeof Chart === "undefined") return;

    const trafficCtx = document.getElementById("trafficChart");
    if (trafficCtx) {
      this.trafficChart = new Chart(trafficCtx, {
        type: "line",
        data: {
          labels: [],
          datasets: [
            {
              label: "Product API Req",
              data: [],
              borderColor: CHART_COLORS.yellow,
              backgroundColor: CHART_COLORS.yellowSoft,
              fill: true,
              tension: 0.25,
              borderWidth: 2,
            },
            {
              label: "Order API Req",
              data: [],
              borderColor: CHART_COLORS.blue,
              backgroundColor: CHART_COLORS.blueSoft,
              fill: true,
              tension: 0.25,
              borderWidth: 2,
            },
            {
              label: "Errors (4xx/5xx)",
              data: [],
              borderColor: CHART_COLORS.red,
              tension: 0.2,
              borderWidth: 1.5,
            },
          ],
        },
        options: baseChartOptions(),
      });
    }

    const distCtx = document.getElementById("distributionChart");
    if (distCtx) {
      this.distributionChart = new Chart(distCtx, {
        type: "bar",
        data: {
          labels: ["No Products"],
          datasets: [
            {
              label: "Stock Units",
              data: [0],
              backgroundColor: CHART_COLORS.yellow,
              borderRadius: 4,
            },
          ],
        },
        options: baseChartOptions(),
      });
    }

    const latencyCtx = document.getElementById("latencyChart");
    if (latencyCtx) {
      this.latencyChart = new Chart(latencyCtx, {
        type: "line",
        data: {
          labels: [],
          datasets: [
            {
              label: "Product Service (ms)",
              data: [],
              borderColor: CHART_COLORS.yellow,
              tension: 0.25,
              borderWidth: 2,
            },
            {
              label: "Order Service (ms)",
              data: [],
              borderColor: CHART_COLORS.green,
              tension: 0.25,
              borderWidth: 2,
            },
          ],
        },
        options: baseChartOptions(),
      });
    }

    const cpuCtx = document.getElementById("overviewCpuChart");
    if (cpuCtx) {
      this.cpuChart = new Chart(cpuCtx, {
        type: "line",
        data: {
          labels: [],
          datasets: [
            {
              label: "EC2 CPU %",
              data: [],
              borderColor: CHART_COLORS.yellow,
              backgroundColor: CHART_COLORS.yellowSoft,
              fill: true,
              borderWidth: 2,
            },
          ],
        },
        options: baseChartOptions(),
      });
    }

    const memCtx = document.getElementById("overviewMemChart");
    if (memCtx) {
      this.memChart = new Chart(memCtx, {
        type: "line",
        data: {
          labels: [],
          datasets: [
            {
              label: "Memory Used %",
              data: [],
              borderColor: CHART_COLORS.blue,
              backgroundColor: CHART_COLORS.blueSoft,
              fill: true,
              borderWidth: 2,
            },
          ],
        },
        options: baseChartOptions(),
      });
    }
  }

  pushTrafficSample(timeLabel, productReq, orderReq, totalErrors) {
    if (!this.trafficChart) return;
    const { labels, datasets } = this.trafficChart.data;
    labels.push(timeLabel);
    datasets[0].data.push(productReq);
    datasets[1].data.push(orderReq);
    datasets[2].data.push(totalErrors);

    if (labels.length > this.maxPoints) {
      labels.shift();
      datasets.forEach((ds) => ds.data.shift());
    }
    this.trafficChart.update("none");
  }

  pushLatencySample(timeLabel, productLatencyMs, orderLatencyMs) {
    if (!this.latencyChart) return;
    const { labels, datasets } = this.latencyChart.data;
    labels.push(timeLabel);
    datasets[0].data.push(productLatencyMs);
    datasets[1].data.push(orderLatencyMs);

    if (labels.length > this.maxPoints) {
      labels.shift();
      datasets.forEach((ds) => ds.data.shift());
    }
    this.latencyChart.update("none");
  }

  updateDistribution(products) {
    if (!this.distributionChart) return;
    if (!products || products.length === 0) {
      this.distributionChart.data.labels = ["Empty Catalog"];
      this.distributionChart.data.datasets[0].data = [0];
    } else {
      const top = products.slice(0, 8);
      this.distributionChart.data.labels = top.map((p) =>
        p.name.length > 16 ? `${p.name.slice(0, 15)}…` : p.name
      );
      this.distributionChart.data.datasets[0].data = top.map((p) => p.stock);
    }
    this.distributionChart.update("none");
  }

  updateCloudWatchSeries(points) {
    if (!points || !points.length) return;
    if (this.cpuChart) {
      this.cpuChart.data.labels = points.map((p) => p.label);
      this.cpuChart.data.datasets[0].data = points.map((p) => p.cpu);
      this.cpuChart.update("none");
    }
    if (this.memChart) {
      this.memChart.data.labels = points.map((p) => p.label);
      this.memChart.data.datasets[0].data = points.map((p) => p.memory);
      this.memChart.update("none");
    }
  }
}
