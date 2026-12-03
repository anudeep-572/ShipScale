/**
 * ShipScale API Client & Endpoint Configuration
 * Keeps endpoint discovery clean across Local Dev (5001/5002) and Nginx Reverse Proxy.
 */

const SETTINGS_KEY = "shipscale_settings_v1";
const TOKEN_SESSION_KEY = "shipscale_control_token_v1";

export function getDefaultSettings() {
  const host = window.location.hostname || "localhost";
  const isProxiedPort =
    window.location.protocol.startsWith("http") &&
    (window.location.port === "" || window.location.port === "80" || window.location.port === "443");

  return {
    productUrl: isProxiedPort ? window.location.origin : `http://${host}:5001`,
    orderUrl: isProxiedPort ? window.location.origin : `http://${host}:5002`,
    controlUrl: isProxiedPort ? window.location.origin : "",
    pollIntervalMs: 10000,
  };
}

export function loadSettings() {
  const defaults = getDefaultSettings();
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw);
    return {
      productUrl: (parsed.productUrl || defaults.productUrl).replace(/\/+$/, ""),
      orderUrl: (parsed.orderUrl || defaults.orderUrl).replace(/\/+$/, ""),
      controlUrl: (parsed.controlUrl || "").replace(/\/+$/, ""),
      pollIntervalMs: Number.isFinite(Number(parsed.pollIntervalMs))
        ? Number(parsed.pollIntervalMs)
        : defaults.pollIntervalMs,
    };
  } catch {
    return defaults;
  }
}

export function saveSettings(nextSettings) {
  const clean = {
    productUrl: (nextSettings.productUrl || "").trim().replace(/\/+$/, ""),
    orderUrl: (nextSettings.orderUrl || "").trim().replace(/\/+$/, ""),
    controlUrl: (nextSettings.controlUrl || "").trim().replace(/\/+$/, ""),
    pollIntervalMs: Number(nextSettings.pollIntervalMs) || 0,
  };
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(clean));
  return clean;
}

export function saveControlToken(token) {
  const clean = (token || "").trim();
  if (clean) {
    sessionStorage.setItem(TOKEN_SESSION_KEY, clean);
  } else {
    sessionStorage.removeItem(TOKEN_SESSION_KEY);
  }
}

export function loadControlToken() {
  return sessionStorage.getItem(TOKEN_SESSION_KEY) || "";
}

export function resetSettings() {
  localStorage.removeItem(SETTINGS_KEY);
  sessionStorage.removeItem(TOKEN_SESSION_KEY);
  return getDefaultSettings();
}

async function requestJson(url, options = {}, timeoutMs = 4500) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const startedAt = performance.now();

  try {
    const response = await fetch(url, {
      ...options,
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers || {}),
      },
      signal: controller.signal,
    });
    const latencyMs = Math.round(performance.now() - startedAt);
    const data = await response.json().catch(() => ({}));

    if (!response.ok) {
      const detailsText = data.details
        ? Object.values(data.details).join(" ")
        : "";
      const err = new Error(
        [data.message || `HTTP ${response.status}`, detailsText]
          .filter(Boolean)
          .join(" — ")
      );
      err.status = response.status;
      err.payload = data;
      throw err;
    }

    return {
      data,
      latencyMs,
      instanceHeader: response.headers.get("X-Service-Instance") || data.instance_id || null,
    };
  } catch (err) {
    if (err.name === "AbortError") {
      throw new Error(`Request timed out after ${timeoutMs}ms (${url})`);
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

export class ShipScaleApi {
  constructor(settings) {
    this.settings = settings;
  }

  updateSettings(settings) {
    this.settings = settings;
  }

  // Health & Telemetry (automatically uses Nginx /health/products & /health/orders when same-origin)
  getProductHealth() {
    const isSameGateway = this.settings.productUrl === this.settings.orderUrl;
    const path = isSameGateway ? "/health/products" : "/health";
    return requestJson(`${this.settings.productUrl}${path}`);
  }

  getOrderHealth(deep = false) {
    const isSameGateway = this.settings.productUrl === this.settings.orderUrl;
    const path = isSameGateway ? "/health/orders" : "/health";
    const suffix = deep ? "?deep=true" : "";
    return requestJson(`${this.settings.orderUrl}${path}${suffix}`);
  }

  // Products
  listProducts({ search = "", inStock = false } = {}) {
    const params = new URLSearchParams();
    if (search.trim()) params.set("search", search.trim());
    if (inStock) params.set("in_stock", "true");
    const qs = params.toString();
    return requestJson(`${this.settings.productUrl}/products${qs ? `?${qs}` : ""}`);
  }

  createProduct(payload) {
    return requestJson(`${this.settings.productUrl}/products`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updateProduct(productId, payload) {
    return requestJson(`${this.settings.productUrl}/products/${productId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  }

  adjustProductStock(productId, delta) {
    return requestJson(`${this.settings.productUrl}/products/${productId}/stock`, {
      method: "PATCH",
      body: JSON.stringify({ delta }),
    });
  }

  deleteProduct(productId) {
    return requestJson(`${this.settings.productUrl}/products/${productId}`, {
      method: "DELETE",
    });
  }

  // Orders
  listOrders({ status = "" } = {}) {
    const params = new URLSearchParams();
    if (status) params.set("status", status);
    const qs = params.toString();
    return requestJson(`${this.settings.orderUrl}/orders${qs ? `?${qs}` : ""}`);
  }

  getOrder(orderId) {
    return requestJson(`${this.settings.orderUrl}/orders/${orderId}`);
  }

  createOrder(payload) {
    return requestJson(`${this.settings.orderUrl}/orders`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  updateOrderStatus(orderId, status) {
    return requestJson(`${this.settings.orderUrl}/orders/${orderId}`, {
      method: "PUT",
      body: JSON.stringify({ status }),
    });
  }

  cancelOrder(orderId) {
    return requestJson(`${this.settings.orderUrl}/orders/${orderId}`, {
      method: "DELETE",
    });
  }

  // Optional Swarm & CloudWatch Control Plane (Phases 4 & 8)
  hasControlPlane() {
    return Boolean(this.settings.controlUrl);
  }

  getClusterNodes() {
    if (!this.hasControlPlane()) {
      return Promise.reject(new Error("Control Plane URL is not configured."));
    }
    return requestJson(`${this.settings.controlUrl}/api/control/nodes`);
  }

  getClusterServices() {
    if (!this.hasControlPlane()) {
      return Promise.reject(new Error("Control Plane URL is not configured."));
    }
    return requestJson(`${this.settings.controlUrl}/api/control/services`);
  }

  scaleService(serviceName, replicas) {
    if (!this.hasControlPlane()) {
      return Promise.reject(
        new Error("Control Plane URL is not configured. Scaling requires the Phase 4 Swarm Manager Control API.")
      );
    }
    const token = loadControlToken();
    return requestJson(`${this.settings.controlUrl}/api/control/scale`, {
      method: "POST",
      headers: token ? { "X-Control-Token": token } : {},
      body: JSON.stringify({ service: serviceName, replicas }),
    });
  }

  getCloudWatchMetrics() {
    if (!this.hasControlPlane()) {
      return Promise.reject(new Error("CloudWatch Control Plane is not configured."));
    }
    return requestJson(`${this.settings.controlUrl}/api/control/monitoring`);
  }
}
