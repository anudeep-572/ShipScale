import {
  ShipScaleApi,
  loadControlToken,
  loadSettings,
  resetSettings,
  saveControlToken,
  saveSettings,
} from "./api.js";
import { DashboardCharts } from "./charts.js";

const VIEW_META = {
  overview: {
    title: "Overview",
    subtitle: "Cluster health, microservice throughput, and live inventory summary",
  },
  products: {
    title: "Products",
    subtitle: "Manage catalog inventory, unit pricing, and stock capacity",
  },
  orders: {
    title: "Orders",
    subtitle: "Orchestrate customer orders with live Product Service stock validation",
  },
  services: {
    title: "Services",
    subtitle: "Microservice health checks, storage status, and replica identifiers",
  },
  infrastructure: {
    title: "Infrastructure",
    subtitle: "Docker Swarm Manager & Worker node topology",
  },
  scaling: {
    title: "Scaling",
    subtitle: "Horizontal replica controls via secure Swarm Control Plane",
  },
  monitoring: {
    title: "Monitoring",
    subtitle: "Live microservice telemetry and Amazon CloudWatch infrastructure metrics",
  },
  settings: {
    title: "Settings",
    subtitle: "API endpoints, polling cadence, and runtime diagnostics",
  },
};

const ORDER_STATUSES = ["CONFIRMED", "PROCESSING", "SHIPPED", "DELIVERED", "CANCELLED"];

const state = {
  activeView: "overview",
  settings: loadSettings(),
  products: [],
  orders: [],
  productHealth: null,
  orderHealth: null,
  productLatencyMs: null,
  orderLatencyMs: null,
  observedInstances: new Map(),
  swarmServices: [],
  scalingHistory: [],
  pollTimer: null,
};

const api = new ShipScaleApi(state.settings);
const charts = new DashboardCharts();

let productModal;
let orderModal;
let orderDetailsModal;

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatCurrency(amount) {
  return `$${Number(amount || 0).toFixed(2)}`;
}

function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function showToast(message, variant = "info") {
  const container = document.getElementById("toastContainer");
  if (!container) return;

  const badgeClass =
    variant === "danger"
      ? "text-bg-danger"
      : variant === "success"
      ? "text-bg-success"
      : "text-bg-dark border border-warning-subtle";

  const el = document.createElement("div");
  el.className = `toast align-items-center ${badgeClass}`;
  el.setAttribute("role", "status");
  el.innerHTML = `
    <div class="d-flex">
      <div class="toast-body">${escapeHtml(message)}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button>
    </div>
  `;
  container.appendChild(el);
  const toast = new bootstrap.Toast(el, { delay: 3200 });
  el.addEventListener("hidden.bs.toast", () => el.remove());
  toast.show();
}

function recordInstanceObservation(serviceName, instanceId, status, storageBackend) {
  if (!instanceId) return;
  const key = `${serviceName}::${instanceId}`;
  const prev = state.observedInstances.get(key) || {
    service: serviceName,
    instanceId,
    status,
    storage: storageBackend || "unknown",
    hits: 0,
  };
  prev.hits += 1;
  prev.status = status;
  if (storageBackend) prev.storage = storageBackend;
  state.observedInstances.set(key, prev);
}

function switchView(viewName, updateHash = true) {
  const target = VIEW_META[viewName] ? viewName : "overview";
  state.activeView = target;

  document.querySelectorAll(".view-panel").forEach((panel) => {
    const isMatch = panel.id === `view-${target}`;
    panel.hidden = !isMatch;
    panel.classList.toggle("active", isMatch);
  });

  document.querySelectorAll(".sidebar-nav .nav-item").forEach((link) => {
    link.classList.toggle("active", link.dataset.view === target);
  });

  document.getElementById("pageTitle").textContent = VIEW_META[target].title;
  document.getElementById("pageSubtitle").textContent = VIEW_META[target].subtitle;

  if (updateHash && window.location.hash !== `#${target}`) {
    history.replaceState(null, "", `#${target}`);
  }

  closeMobileSidebar();
}

function openMobileSidebar() {
  document.getElementById("sidebar").classList.add("open");
  document.getElementById("sidebarBackdrop").classList.add("show");
}

function closeMobileSidebar() {
  document.getElementById("sidebar").classList.remove("open");
  document.getElementById("sidebarBackdrop").classList.remove("show");
}

async function refreshTelemetryAndData() {
  const timeLabel = new Date().toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });

  // 1. Probe health endpoints independently so one failing service never blocks the other
  const [pHealthRes, oHealthRes, productsRes, ordersRes] = await Promise.allSettled([
    api.getProductHealth(),
    api.getOrderHealth(true),
    api.listProducts({
      search: document.getElementById("productSearchInput")?.value || "",
      inStock: Boolean(document.getElementById("inStockOnlySwitch")?.checked),
    }),
    api.listOrders({
      status: document.getElementById("orderStatusFilter")?.value || "",
    }),
  ]);

  if (pHealthRes.status === "fulfilled") {
    state.productHealth = pHealthRes.value.data;
    state.productLatencyMs = pHealthRes.value.latencyMs;
    recordInstanceObservation(
      "product-service",
      pHealthRes.value.data.instance_id,
      pHealthRes.value.data.status,
      pHealthRes.value.data.storage?.backend
    );
  } else {
    state.productHealth = null;
    state.productLatencyMs = null;
  }

  if (oHealthRes.status === "fulfilled") {
    state.orderHealth = oHealthRes.value.data;
    state.orderLatencyMs = oHealthRes.value.latencyMs;
    recordInstanceObservation(
      "order-service",
      oHealthRes.value.data.instance_id,
      oHealthRes.value.data.status,
      oHealthRes.value.data.storage?.backend
    );
  } else {
    state.orderHealth = null;
    state.orderLatencyMs = null;
  }

  if (productsRes.status === "fulfilled") {
    state.products = productsRes.value.data.products || [];
  }

  if (ordersRes.status === "fulfilled") {
    state.orders = ordersRes.value.data.orders || [];
  }

  // Push live telemetry samples to charts
  const pReq = state.productHealth?.metrics?.total_requests || 0;
  const oReq = state.orderHealth?.metrics?.total_requests || 0;
  const totalErr =
    (state.productHealth?.metrics?.error_requests || 0) +
    (state.orderHealth?.metrics?.error_requests || 0);
  charts.pushTrafficSample(timeLabel, pReq, oReq, totalErr);
  charts.pushLatencySample(
    timeLabel,
    state.productLatencyMs ?? 0,
    state.orderLatencyMs ?? 0
  );
  charts.updateDistribution(state.products);

  // Optional Control Plane refresh
  if (api.hasControlPlane()) {
    await refreshControlPlane();
  }

  renderAll(timeLabel);
}

async function refreshControlPlane() {
  try {
    const [nodesRes, servicesRes, cwRes] = await Promise.allSettled([
      api.getClusterNodes(),
      api.getClusterServices(),
      api.getCloudWatchMetrics(),
    ]);

    if (nodesRes.status === "fulfilled") {
      renderSwarmNodes(nodesRes.value.data.nodes || []);
      document.getElementById("infraUnavailableBanner").hidden = true;
      document.getElementById("infraStatusChip").textContent = "Connected";
      document.getElementById("infraStatusChip").className = "badge-chip badge-live";
      document.getElementById("clusterModeBadge").textContent = "MODE: SWARM";
    }

    if (servicesRes.status === "fulfilled") {
      state.swarmServices = servicesRes.value.data.services || [];
      document.getElementById("scalingUnavailableBanner").hidden = true;
      syncScalingReadout();
    }

    if (cwRes.status === "fulfilled") {
      const cw = cwRes.value.data;
      document.getElementById("kpiCpuUsage").textContent = `${cw.cpu_percent ?? "N/A"}%`;
      document.getElementById("kpiCpuUsage").classList.remove("text-muted-val");
      document.getElementById("kpiCpuNote").textContent = "CloudWatch live";
      document.getElementById("kpiMemoryUsage").textContent = `${cw.memory_percent ?? "N/A"}%`;
      document.getElementById("kpiMemoryUsage").classList.remove("text-muted-val");
      document.getElementById("kpiMemoryNote").textContent = "CloudWatch Agent live";
      document.getElementById("monCloudWatchState").textContent = "Active";
      document.getElementById("monCloudWatchState").classList.remove("text-muted-val");
      document.getElementById("cwCpuVal").textContent = `${cw.cpu_percent ?? "N/A"}%`;
      document.getElementById("cwRamVal").textContent = `${cw.memory_percent ?? "N/A"}%`;
      document.getElementById("cwDiskVal").textContent = `${cw.disk_percent ?? "N/A"}%`;
      document.getElementById("cwNetVal").textContent = cw.network_summary || "N/A";
      document.getElementById("overviewCpuOverlay").hidden = true;
      document.getElementById("overviewMemOverlay").hidden = true;
      document.getElementById("cpuChartBadge").textContent = "Live";
      document.getElementById("cpuChartBadge").className = "badge-chip badge-live";
      document.getElementById("memChartBadge").textContent = "Live";
      document.getElementById("memChartBadge").className = "badge-chip badge-live";
      charts.updateCloudWatchSeries(cw.series || []);
    }
  } catch {
    // Keep unavailable state honest
  }
}

function renderAll(timeLabel) {
  renderGlobalStatus(timeLabel);
  renderOverviewKpis();
  renderProductsTable();
  renderOrdersTable();
  renderServicesView();
  renderMonitoringView();
  renderSettingsDiagnostics();
}

function renderGlobalStatus(timeLabel) {
  const dot = document.getElementById("globalStatusDot");
  const text = document.getElementById("globalStatusText");
  const sync = document.getElementById("globalLastSync");

  const upCount = [state.productHealth, state.orderHealth].filter(
    (h) => h && h.status === "healthy"
  ).length;

  if (upCount === 2) {
    dot.className = "status-dot ok";
    text.textContent = "All services operational";
  } else if (upCount === 1) {
    dot.className = "status-dot warn";
    text.textContent = "Partial degradation (1/2 up)";
  } else {
    dot.className = "status-dot down";
    text.textContent = "Services unreachable";
  }
  sync.textContent = `Last sync ${timeLabel}`;
}

function renderOverviewKpis() {
  const totalProducts = state.products.length;
  const totalStock = state.products.reduce((acc, p) => acc + Number(p.stock || 0), 0);
  const totalOrders = state.orders.length;
  const activeOrders = state.orders.filter((o) => o.status !== "CANCELLED").length;

  const upServices = [state.productHealth, state.orderHealth].filter(
    (h) => h && h.status === "healthy"
  ).length;
  const availabilityPct = Math.round((upServices / 2) * 100);

  document.getElementById("kpiTotalProducts").textContent = totalProducts;
  document.getElementById("kpiProductStockNote").textContent = `${totalStock} units in stock`;

  document.getElementById("kpiTotalOrders").textContent = totalOrders;
  document.getElementById("kpiOrderVolumeNote").textContent = `${activeOrders} active orders`;

  document.getElementById("kpiRunningServices").textContent = `${upServices} / 2`;
  document.getElementById("kpiAvailabilityNote").textContent = `Availability: ${availabilityPct}%`;

  const observedCount = state.observedInstances.size;
  const swarmReplicas = state.swarmServices.reduce(
    (sum, s) => sum + Number(s.running_replicas || 0),
    0
  );
  document.getElementById("kpiTotalReplicas").textContent =
    state.swarmServices.length > 0 ? swarmReplicas : observedCount || "0";
  document.getElementById("kpiReplicasNote").textContent =
    state.swarmServices.length > 0
      ? `Across ${state.swarmServices.length} Swarm services`
      : api.hasControlPlane()
      ? "Swarm Control Plane connected"
      : "Observed instances (local mode)";
}

function syncScalingReadout() {
  const selected = document.getElementById("scaleServiceSelect")?.value;
  const match = state.swarmServices.find((s) => s.short_name === selected);
  const currentEl = document.getElementById("currentReplicaCount");
  if (currentEl) {
    currentEl.textContent = match ? String(match.running_replicas) : "—";
  }
}

function renderProductsTable() {
  const tbody = document.getElementById("productsTableBody");
  if (!tbody) return;

  if (!state.productHealth && state.products.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">Product Service unreachable at <code>${escapeHtml(state.settings.productUrl)}</code>. Start the service or update Settings.</td></tr>`;
    return;
  }

  if (state.products.length === 0) {
    tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">No products match your filter. Click <strong>Add Product</strong> to create your first item.</td></tr>`;
    return;
  }

  tbody.innerHTML = state.products
    .map((p) => {
      const stockBadge =
        p.stock === 0
          ? `<span class="status-pill status-down">Out of Stock</span>`
          : p.stock <= 5
          ? `<span class="status-pill status-pending">Low Stock</span>`
          : `<span class="status-pill status-healthy">In Stock</span>`;

      return `
        <tr>
          <td class="mono text-secondary">#${p.id}</td>
          <td>
            <div class="fw-semibold">${escapeHtml(p.name)}</div>
            <div class="small text-secondary text-truncate" style="max-width: 340px;">${escapeHtml(p.description || "No description")}</div>
          </td>
          <td class="text-end mono">${formatCurrency(p.price)}</td>
          <td class="text-end mono fw-semibold">${p.stock}</td>
          <td>${stockBadge}</td>
          <td class="small text-secondary mono">${escapeHtml(formatDate(p.created_at))}</td>
          <td class="text-end">
            <div class="d-inline-flex gap-1">
              <button class="btn btn-surface btn-sm" type="button" data-action="edit-product" data-id="${p.id}">Edit</button>
              <button class="btn btn-surface btn-sm text-danger" type="button" data-action="delete-product" data-id="${p.id}">Delete</button>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");
}

function renderOrdersTable() {
  const tbody = document.getElementById("ordersTableBody");
  if (!tbody) return;

  if (!state.orderHealth && state.orders.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-cell">Order Service unreachable at <code>${escapeHtml(state.settings.orderUrl)}</code>. Start the service or update Settings.</td></tr>`;
    return;
  }

  if (state.orders.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-cell">No orders found. Click <strong>Create Order</strong> to place an order through Product Service.</td></tr>`;
    return;
  }

  tbody.innerHTML = state.orders
    .map((o) => {
      const statusClass =
        o.status === "DELIVERED" || o.status === "CONFIRMED"
          ? "status-healthy"
          : o.status === "CANCELLED"
          ? "status-cancelled"
          : o.status === "SHIPPED"
          ? "status-info"
          : "status-pending";

      const isTerminal = o.status === "CANCELLED" || o.status === "DELIVERED";
      const statusOptions = ORDER_STATUSES.map(
        (s) => `<option value="${s}" ${s === o.status ? "selected" : ""}>${s}</option>`
      ).join("");

      return `
        <tr>
          <td class="mono text-secondary">#${o.id}</td>
          <td>
            <div class="fw-semibold">${escapeHtml(o.product_name)}</div>
            <div class="small text-secondary mono">Product #${o.product_id}</div>
          </td>
          <td class="text-end mono">${formatCurrency(o.unit_price)}</td>
          <td class="text-end mono">${o.quantity}</td>
          <td class="text-end mono fw-semibold">${formatCurrency(o.total_price)}</td>
          <td><span class="status-pill ${statusClass}">${escapeHtml(o.status)}</span></td>
          <td class="small text-secondary mono">${escapeHtml(formatDate(o.created_at))}</td>
          <td class="text-end">
            <div class="d-inline-flex align-items-center gap-1">
              <button class="btn btn-surface btn-sm" type="button" data-action="view-order" data-id="${o.id}">Details</button>
              <select class="form-select form-select-sm mono" style="width: 120px;" data-action="status-order" data-id="${o.id}" ${isTerminal ? "disabled" : ""} aria-label="Change status for order ${o.id}">
                ${statusOptions}
              </select>
              <button class="btn btn-surface btn-sm text-danger" type="button" data-action="cancel-order" data-id="${o.id}" ${isTerminal ? "disabled" : ""}>Cancel</button>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");
}

function renderServicesView() {
  document.getElementById("psEndpointMeta").textContent = state.settings.productUrl;
  document.getElementById("osEndpointMeta").textContent = state.settings.orderUrl;

  const psBadge = document.getElementById("psHealthBadge");
  if (state.productHealth) {
    const ok = state.productHealth.status === "healthy";
    psBadge.textContent = ok ? "Healthy" : "Degraded";
    psBadge.className = `status-pill ${ok ? "status-healthy" : "status-down"}`;
    document.getElementById("psInstanceId").textContent = state.productHealth.instance_id || "—";
    document.getElementById("psVersion").textContent = state.productHealth.version || "—";
    document.getElementById("psStorage").textContent = `${state.productHealth.storage?.backend || "—"} (${state.productHealth.storage?.connected ? "connected" : "disconnected"})`;
    document.getElementById("psReplicas").textContent = [...state.observedInstances.values()].filter((i) => i.service === "product-service").length;
    document.getElementById("psRequests").textContent = `${state.productHealth.metrics?.total_requests ?? 0} / ${state.productHealth.metrics?.error_requests ?? 0}`;
    document.getElementById("psLatency").textContent = `${state.productLatencyMs ?? 0} ms`;
  } else {
    psBadge.textContent = "Unreachable";
    psBadge.className = "status-pill status-down";
    ["psInstanceId", "psVersion", "psStorage", "psRequests", "psLatency"].forEach((id) => {
      document.getElementById(id).textContent = "—";
    });
  }

  const osBadge = document.getElementById("osHealthBadge");
  if (state.orderHealth) {
    const ok = state.orderHealth.status === "healthy";
    osBadge.textContent = ok ? "Healthy" : "Degraded";
    osBadge.className = `status-pill ${ok ? "status-healthy" : "status-down"}`;
    document.getElementById("osInstanceId").textContent = state.orderHealth.instance_id || "—";
    document.getElementById("osVersion").textContent = state.orderHealth.version || "—";
    document.getElementById("osStorage").textContent = `${state.orderHealth.storage?.backend || "—"} (${state.orderHealth.storage?.connected ? "connected" : "disconnected"})`;
    const upstreamOk = state.orderHealth.dependencies?.product_service?.reachable;
    document.getElementById("osUpstream").textContent = upstreamOk ? "Reachable" : "Unreachable";
    document.getElementById("osRequests").textContent = `${state.orderHealth.metrics?.total_requests ?? 0} / ${state.orderHealth.metrics?.error_requests ?? 0}`;
    document.getElementById("osLatency").textContent = `${state.orderLatencyMs ?? 0} ms`;
  } else {
    osBadge.textContent = "Unreachable";
    osBadge.className = "status-pill status-down";
    ["osInstanceId", "osVersion", "osStorage", "osUpstream", "osRequests", "osLatency"].forEach((id) => {
      document.getElementById(id).textContent = "—";
    });
  }

  const instBody = document.getElementById("instancesTableBody");
  const rows = [...state.observedInstances.values()];
  if (rows.length === 0) {
    instBody.innerHTML = `<tr><td colspan="5" class="empty-cell">No instances observed yet.</td></tr>`;
  } else {
    instBody.innerHTML = rows
      .map(
        (r) => `
      <tr>
        <td class="fw-semibold">${escapeHtml(r.service)}</td>
        <td class="mono">${escapeHtml(r.instanceId)}</td>
        <td><span class="status-pill status-healthy">${escapeHtml(r.status)}</span></td>
        <td class="mono">${escapeHtml(r.storage)}</td>
        <td class="text-end mono">${r.hits}</td>
      </tr>
    `
      )
      .join("");
  }
}

function renderSwarmNodes(nodes) {
  const tbody = document.getElementById("swarmNodesTableBody");
  if (!nodes.length) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty-cell">No Swarm nodes returned.</td></tr>`;
    return;
  }
  tbody.innerHTML = nodes
    .map(
      (n) => `
    <tr>
      <td class="mono">${escapeHtml(n.id)}</td>
      <td class="fw-semibold">${escapeHtml(n.hostname)}</td>
      <td class="mono">${escapeHtml(n.role)}</td>
      <td><span class="status-pill ${n.availability === "active" ? "status-healthy" : "status-pending"}">${escapeHtml(n.availability)}</span></td>
      <td class="mono">${escapeHtml(n.manager_status || "—")}</td>
      <td class="mono">${n.running_tasks ?? 0}</td>
    </tr>
  `
    )
    .join("");
}

function renderMonitoringView() {
  const pReq = state.productHealth?.metrics?.total_requests || 0;
  const oReq = state.orderHealth?.metrics?.total_requests || 0;
  const pErr = state.productHealth?.metrics?.error_requests || 0;
  const oErr = state.orderHealth?.metrics?.error_requests || 0;

  const latencies = [state.productLatencyMs, state.orderLatencyMs].filter((v) => v !== null);
  const avgLat = latencies.length
    ? `${Math.round(latencies.reduce((a, b) => a + b, 0) / latencies.length)} ms`
    : "—";

  document.getElementById("monAvgLatency").textContent = avgLat;
  document.getElementById("monTotalRequests").textContent = pReq + oReq;
  document.getElementById("monErrorCount").textContent = pErr + oErr;
}

function renderSettingsDiagnostics() {
  document.getElementById("diagOrigin").textContent = window.location.origin || "file://";
  document.getElementById("diagMode").textContent = api.hasControlPlane()
    ? "Swarm + Control Plane"
    : "Local Direct Microservices";
  document.getElementById("diagProductDb").textContent =
    state.productHealth?.storage?.backend || "unknown";
  document.getElementById("diagOrderDb").textContent =
    state.orderHealth?.storage?.backend || "unknown";
}

function appendScalingHistory(service, requested, outcome, ok) {
  state.scalingHistory.unshift({
    ts: new Date().toLocaleTimeString(),
    service,
    requested,
    outcome,
    ok,
  });
  const tbody = document.getElementById("scalingHistoryBody");
  tbody.innerHTML = state.scalingHistory
    .slice(0, 12)
    .map(
      (item) => `
    <tr>
      <td class="mono text-secondary">${escapeHtml(item.ts)}</td>
      <td class="mono">${escapeHtml(item.service)}</td>
      <td class="mono">${item.requested}</td>
      <td><span class="status-pill ${item.ok ? "status-healthy" : "status-down"}">${escapeHtml(item.outcome)}</span></td>
    </tr>
  `
    )
    .join("");
}

// ---------- Product Modal Actions ----------
function openAddProductModal() {
  document.getElementById("productModalTitle").textContent = "Add Product";
  document.getElementById("productIdInput").value = "";
  document.getElementById("productNameInput").value = "";
  document.getElementById("productDescInput").value = "";
  document.getElementById("productPriceInput").value = "";
  document.getElementById("productStockInput").value = "10";
  document.getElementById("productFormError").classList.add("d-none");
  productModal.show();
}

function openEditProductModal(productId) {
  const product = state.products.find((p) => p.id === productId);
  if (!product) return;
  document.getElementById("productModalTitle").textContent = `Edit Product #${product.id}`;
  document.getElementById("productIdInput").value = product.id;
  document.getElementById("productNameInput").value = product.name;
  document.getElementById("productDescInput").value = product.description || "";
  document.getElementById("productPriceInput").value = product.price;
  document.getElementById("productStockInput").value = product.stock;
  document.getElementById("productFormError").classList.add("d-none");
  productModal.show();
}

async function handleProductFormSubmit(event) {
  event.preventDefault();
  const errEl = document.getElementById("productFormError");
  errEl.classList.add("d-none");

  const id = document.getElementById("productIdInput").value;
  const payload = {
    name: document.getElementById("productNameInput").value.trim(),
    description: document.getElementById("productDescInput").value.trim(),
    price: Number(document.getElementById("productPriceInput").value),
    stock: Number.parseInt(document.getElementById("productStockInput").value, 10),
  };

  try {
    if (id) {
      await api.updateProduct(id, payload);
      showToast(`Updated product #${id}.`, "success");
    } else {
      await api.createProduct(payload);
      showToast(`Created product "${payload.name}".`, "success");
    }
    productModal.hide();
    await refreshTelemetryAndData();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("d-none");
  }
}

// ---------- Order Modal Actions ----------
function updateOrderPreview() {
  const select = document.getElementById("orderProductSelect");
  const qty = Math.max(1, Number.parseInt(document.getElementById("orderQuantityInput").value || "1", 10));
  const selectedId = Number(select.value);
  const prod = state.products.find((p) => p.id === selectedId);
  const total = prod ? prod.price * qty : 0;
  document.getElementById("orderTotalPreview").textContent = formatCurrency(total);
}

async function openCreateOrderModal() {
  if (state.products.length === 0) {
    try {
      const res = await api.listProducts();
      state.products = res.data.products || [];
    } catch {
      // handled below
    }
  }

  const select = document.getElementById("orderProductSelect");
  const errEl = document.getElementById("orderFormError");
  errEl.classList.add("d-none");

  if (state.products.length === 0) {
    select.innerHTML = `<option value="">No products available — add a product first</option>`;
    document.getElementById("submitOrderBtn").disabled = true;
  } else {
    document.getElementById("submitOrderBtn").disabled = false;
    select.innerHTML = state.products
      .map(
        (p) =>
          `<option value="${p.id}" ${p.stock <= 0 ? "disabled" : ""}>#${p.id} ${escapeHtml(p.name)} — ${formatCurrency(p.price)} (${p.stock} in stock)</option>`
      )
      .join("");
  }

  document.getElementById("orderQuantityInput").value = "1";
  updateOrderPreview();
  orderModal.show();
}

async function handleOrderFormSubmit(event) {
  event.preventDefault();
  const errEl = document.getElementById("orderFormError");
  errEl.classList.add("d-none");

  const productId = Number.parseInt(document.getElementById("orderProductSelect").value, 10);
  const quantity = Number.parseInt(document.getElementById("orderQuantityInput").value, 10);

  if (!productId) {
    errEl.textContent = "Please select a valid product.";
    errEl.classList.remove("d-none");
    return;
  }

  try {
    const res = await api.createOrder({ product_id: productId, quantity });
    showToast(`Order #${res.data.id} confirmed (${formatCurrency(res.data.total_price)}).`, "success");
    orderModal.hide();
    await refreshTelemetryAndData();
  } catch (err) {
    errEl.textContent = err.message;
    errEl.classList.remove("d-none");
  }
}

async function showOrderDetails(orderId) {
  try {
    const res = await api.getOrder(orderId);
    const o = res.data;
    document.getElementById("orderDetailsTitle").textContent = `Order #${o.id}`;
    document.getElementById("orderDetailsBody").innerHTML = `
      <div><dt>Product</dt><dd>${escapeHtml(o.product_name)} <span class="mono text-secondary">(#${o.product_id})</span></dd></div>
      <div><dt>Status</dt><dd class="mono">${escapeHtml(o.status)}</dd></div>
      <div><dt>Unit Price</dt><dd class="mono">${formatCurrency(o.unit_price)}</dd></div>
      <div><dt>Quantity</dt><dd class="mono">${o.quantity}</dd></div>
      <div><dt>Total Price</dt><dd class="mono">${formatCurrency(o.total_price)}</dd></div>
      <div><dt>Created At</dt><dd class="mono">${escapeHtml(formatDate(o.created_at))}</dd></div>
    `;
    orderDetailsModal.show();
  } catch (err) {
    showToast(err.message, "danger");
  }
}

// ---------- Settings & Polling ----------
function populateSettingsForm() {
  document.getElementById("settingProductUrl").value = state.settings.productUrl;
  document.getElementById("settingOrderUrl").value = state.settings.orderUrl;
  document.getElementById("settingControlUrl").value = state.settings.controlUrl;
  document.getElementById("settingControlToken").value = loadControlToken();
  document.getElementById("settingPollInterval").value = String(state.settings.pollIntervalMs);
}

function resetPollingTimer() {
  if (state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
  if (state.settings.pollIntervalMs > 0) {
    state.pollTimer = setInterval(refreshTelemetryAndData, state.settings.pollIntervalMs);
  }
}

function bindEvents() {
  // Navigation
  document.querySelectorAll(".sidebar-nav .nav-item, [data-view-jump]").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.preventDefault();
      switchView(el.dataset.view || el.dataset.viewJump);
    });
  });

  document.getElementById("openSidebarBtn").addEventListener("click", openMobileSidebar);
  document.getElementById("closeSidebarBtn").addEventListener("click", closeMobileSidebar);
  document.getElementById("sidebarBackdrop").addEventListener("click", closeMobileSidebar);

  // Topbar actions
  document.getElementById("refreshNowBtn").addEventListener("click", refreshTelemetryAndData);
  document.getElementById("quickOrderBtn").addEventListener("click", openCreateOrderModal);

  // Products view
  document.getElementById("openAddProductBtn").addEventListener("click", openAddProductModal);
  document.getElementById("productForm").addEventListener("submit", handleProductFormSubmit);
  document.getElementById("productSearchInput").addEventListener("input", refreshTelemetryAndData);
  document.getElementById("inStockOnlySwitch").addEventListener("change", refreshTelemetryAndData);

  document.getElementById("productsTableBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const id = Number(btn.dataset.id);
    if (btn.dataset.action === "edit-product") {
      openEditProductModal(id);
    } else if (btn.dataset.action === "delete-product") {
      if (!window.confirm(`Delete product #${id}?`)) return;
      try {
        await api.deleteProduct(id);
        showToast(`Product #${id} deleted.`, "success");
        await refreshTelemetryAndData();
      } catch (err) {
        showToast(err.message, "danger");
      }
    }
  });

  // Orders view
  document.getElementById("openCreateOrderBtn").addEventListener("click", openCreateOrderModal);
  document.getElementById("orderForm").addEventListener("submit", handleOrderFormSubmit);
  document.getElementById("orderProductSelect").addEventListener("change", updateOrderPreview);
  document.getElementById("orderQuantityInput").addEventListener("input", updateOrderPreview);
  document.getElementById("orderStatusFilter").addEventListener("change", refreshTelemetryAndData);

  document.getElementById("ordersTableBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const id = Number(btn.dataset.id);
    if (btn.dataset.action === "view-order") {
      await showOrderDetails(id);
    } else if (btn.dataset.action === "cancel-order") {
      if (!window.confirm(`Cancel order #${id} and restore product stock?`)) return;
      try {
        await api.cancelOrder(id);
        showToast(`Order #${id} cancelled and stock restored.`, "success");
        await refreshTelemetryAndData();
      } catch (err) {
        showToast(err.message, "danger");
      }
    }
  });

  document.getElementById("ordersTableBody").addEventListener("change", async (e) => {
    const sel = e.target.closest("select[data-action='status-order']");
    if (!sel) return;
    const id = Number(sel.dataset.id);
    try {
      await api.updateOrderStatus(id, sel.value);
      showToast(`Order #${id} updated to ${sel.value}.`, "success");
      await refreshTelemetryAndData();
    } catch (err) {
      showToast(err.message, "danger");
      await refreshTelemetryAndData();
    }
  });

  // Services 5x LB probe
  document.getElementById("probeInstancesBtn").addEventListener("click", async () => {
    for (let i = 0; i < 5; i += 1) {
      await Promise.allSettled([api.getProductHealth(), api.getOrderHealth()]);
    }
    await refreshTelemetryAndData();
    showToast("Completed 5x service probe.", "info");
  });

  // Scaling controls
  const desiredInput = document.getElementById("desiredReplicaInput");
  document.getElementById("scaleServiceSelect").addEventListener("change", syncScalingReadout);
  document.getElementById("scaleDownBtn").addEventListener("click", () => {
    desiredInput.value = Math.max(1, Number(desiredInput.value || 1) - 1);
  });
  document.getElementById("scaleUpBtn").addEventListener("click", () => {
    desiredInput.value = Math.min(10, Number(desiredInput.value || 1) + 1);
  });
  document.getElementById("scalingForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const service = document.getElementById("scaleServiceSelect").value;
    const replicas = Number.parseInt(desiredInput.value, 10);
    try {
      await api.scaleService(service, replicas);
      appendScalingHistory(service, replicas, "Scaled", true);
      showToast(`Scaled ${service} to ${replicas} replicas.`, "success");
      await refreshTelemetryAndData();
    } catch (err) {
      appendScalingHistory(service, replicas, err.status === 401 ? "Unauthorized" : "Control API Offline", false);
      showToast(err.message, "danger");
    }
  });

  // Settings form
  document.getElementById("settingsForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    state.settings = saveSettings({
      productUrl: document.getElementById("settingProductUrl").value,
      orderUrl: document.getElementById("settingOrderUrl").value,
      controlUrl: document.getElementById("settingControlUrl").value,
      pollIntervalMs: document.getElementById("settingPollInterval").value,
    });
    saveControlToken(document.getElementById("settingControlToken").value);
    api.updateSettings(state.settings);
    resetPollingTimer();
    await refreshTelemetryAndData();
    showToast("Settings saved.", "success");
  });

  document.getElementById("resetSettingsBtn").addEventListener("click", async () => {
    state.settings = resetSettings();
    api.updateSettings(state.settings);
    populateSettingsForm();
    resetPollingTimer();
    await refreshTelemetryAndData();
    showToast("Restored default settings.", "info");
  });

  document.getElementById("testConnectionsBtn").addEventListener("click", async () => {
    await refreshTelemetryAndData();
    const okCount = [state.productHealth, state.orderHealth].filter(Boolean).length;
    showToast(`Connection check complete: ${okCount}/2 services reachable.`, okCount === 2 ? "success" : "danger");
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  productModal = new bootstrap.Modal(document.getElementById("productModal"));
  orderModal = new bootstrap.Modal(document.getElementById("orderModal"));
  orderDetailsModal = new bootstrap.Modal(document.getElementById("orderDetailsModal"));

  charts.initAll();
  populateSettingsForm();
  bindEvents();

  const initialHash = window.location.hash.replace(/^#/, "");
  switchView(initialHash || "overview", false);

  await refreshTelemetryAndData();
  resetPollingTimer();
});
