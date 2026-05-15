import axios from "axios";
import type {
  AnomalyScoresResult,
  NetworkSummary,
  VendorCompare,
} from "../types";

const BASE_URL = import.meta.env.VITE_API_URL || "";

export const apiClient = axios.create({
  baseURL: BASE_URL,
  timeout: 30000,
});

// Attach JWT token to every request
apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem("ran_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Unwrap standard envelope + redirect on 401
apiClient.interceptors.response.use(
  (res) => {
    // Auto-unwrap {"status":"success","data":{...}} → the inner data
    if (
      res.data &&
      typeof res.data === "object" &&
      res.data.status === "success" &&
      "data" in res.data
    ) {
      return { ...res, data: res.data.data };
    }
    return res;
  },
  (err) => {
    if (err.response?.status === 401) {
      localStorage.removeItem("ran_token");
      localStorage.removeItem("ran-auth"); // clear Zustand persisted state so login page shows
      window.location.href = "/login";
    }
    return Promise.reject(err);
  }
);

// ── Auth ──────────────────────────────────────────────────────────────────────
export const login = async (username: string, password: string) => {
  const form = new URLSearchParams({ username, password });
  // Auth endpoints use legacy path (token endpoint is not versioned)
  const { data } = await apiClient.post("/api/auth/token", form, {
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
  });
  return data;
};

export const getMe = async () => {
  const { data } = await apiClient.get("/api/v1/auth/me");
  return data;
};

// ── KPI ───────────────────────────────────────────────────────────────────────
export const listKpis = async (category?: string) => {
  const { data } = await apiClient.get("/api/v1/kpi/list", { params: { category } });
  return data.kpis;
};

export const getNetworkSummary = async (vendor?: string) => {
  const { data } = await apiClient.get("/api/v1/kpi/summary", { params: { vendor } });
  return data as NetworkSummary;
};

export const listCells = async (params?: {
  vendor?: string;
  region?: string;
  cluster?: string;
  cell_id?: string;
  page?: number;
  page_size?: number;
  sort_by?: string;
}) => {
  const { data } = await apiClient.get("/api/v1/kpi/cells", { params });
  return data;
};

export const getKpiTimeseries = async (
  cell_id: string,
  kpi_name: string,
  vendor: string,
  hours = 24,
  page = 1,
  page_size = 20
) => {
  const { data } = await apiClient.get("/api/v1/kpi/timeseries", {
    params: { cell_id, kpi_name, vendor, hours, page, page_size },
  });
  return data;
};

export const getKpiSnapshot = async (cell_id: string, vendor: string) => {
  const { data } = await apiClient.get("/api/v1/kpi/snapshot", {
    params: { cell_id, vendor },
  });
  return data;
};

export const compareVendors = async (kpi_name: string, hours = 24) => {
  const { data } = await apiClient.get("/api/v1/kpi/vendor-compare", {
    params: { kpi_name, hours },
  });
  return data as VendorCompare;
};

export const getWorstCells = async (params?: {
  vendor?: string;
  region?: string;
  cluster?: string;
  limit?: number;
  kpi_name?: string;
}) => {
  const { data } = await apiClient.get("/api/v1/kpi/worst-cells", { params });
  return data;
};

// ── Alerts ────────────────────────────────────────────────────────────────────
export const getActiveAlerts = async (params?: {
  vendor?: string;
  severity?: string;
  rule_id?: string;
  cell_id?: string;
  source?: string;
  page?: number;
  page_size?: number;
  sort_by?: string;
  sort_dir?: string;
}) => {
  const { data } = await apiClient.get("/api/v1/alerts/active", { params });
  return data;
};

export const getAlertHistory = async (params?: {
  vendor?: string;
  severity?: string;
  cell_id?: string;
  source?: string;
  hours?: number;
  page?: number;
  page_size?: number;
  sort_by?: string;
  sort_dir?: string;
}) => {
  const { data } = await apiClient.get("/api/v1/alerts/history", { params });
  return data;
};

export const getAlertStats = async (vendor?: string) => {
  const { data } = await apiClient.get("/api/v1/alerts/stats", { params: { vendor } });
  return data;
};

export const acknowledgeAlert = async (alert_id: string) => {
  const { data } = await apiClient.patch(`/api/v1/alerts/${alert_id}/acknowledge`);
  return data;
};

export const sendWebhook = async (url: string, payload: Record<string, unknown>) => {
  const { data } = await apiClient.post("/api/v1/alerts/webhook/send", { url, payload });
  return data;
};

// ── RCA ───────────────────────────────────────────────────────────────────────
export const triggerRCA = async (
  cell_id: string,
  vendor: string,
  llm_provider?: string,
  kpi_snapshot?: Record<string, number>
) => {
  const { data } = await apiClient.post(
    "/api/v1/rca/analyze",
    { cell_id, vendor, llm_provider, kpi_snapshot },
    { timeout: 120_000 },
  );
  return data;
};

export const listCorrelationRules = async () => {
  const { data } = await apiClient.get("/api/v1/rca/rules");
  return data.rules;
};

export const correlateRCA = async (
  cell_id: string,
  vendor: string,
  kpi_snapshot: Record<string, number>
) => {
  const { data } = await apiClient.post(
    "/api/v1/rca/correlate",
    { cell_id, vendor, kpi_snapshot },
    { timeout: 30_000 }
  );
  return data;
};

// ── Prediction ────────────────────────────────────────────────────────────────
export const getForecast = async (
  cell_id: string,
  vendor: string,
  kpi_name: string,
  horizon_hours = 24,
  with_insights = false
) => {
  const { data } = await apiClient.post("/api/v1/predict/forecast", {
    cell_id,
    vendor,
    kpi_name,
    horizon_hours,
    with_insights,
  });
  return data;
};

export const getCapacityRisk = async (vendor?: string) => {
  const { data } = await apiClient.get("/api/v1/predict/capacity-risk", {
    params: { vendor },
  });
  return data;
};

export const getAnomalyScore = async (cell_id: string, vendor: string) => {
  const { data } = await apiClient.get("/api/v1/predict/anomaly-score", {
    params: { cell_id, vendor },
  });
  return data;
};

export const getAllAnomalyScores = async (params?: {
  vendor?: string;
  threshold?: number;
  page?: number;
  page_size?: number;
}) => {
  const { data } = await apiClient.get("/api/v1/predict/anomaly-scores", { params });
  return data as AnomalyScoresResult;
};

// ── Chat ──────────────────────────────────────────────────────────────────────
export const sendChatMessage = async (
  message: string,
  session_id: string,
  kpi_context?: Record<string, unknown>,
  llm_provider?: string
) => {
  const { data } = await apiClient.post("/api/v1/chat/message", {
    message,
    session_id,
    kpi_context,
    llm_provider,
  });
  return data;
};

export const clearChatSession = async (session_id: string) => {
  await apiClient.post("/api/v1/chat/clear", { session_id });
};

// ── Training ──────────────────────────────────────────────────────────────────
export const getTrainingStatus = async () => {
  const { data } = await apiClient.get("/api/v1/train/status");
  return data;
};

export const triggerTraining = async () => {
  const { data } = await apiClient.post("/api/v1/train/trigger");
  return data;
};

export const getMlflowRuns = async (limit = 10) => {
  const { data } = await apiClient.get("/api/v1/train/mlflow-runs", { params: { limit } });
  return data;
};

// ── Ingest ────────────────────────────────────────────────────────────────────
export const uploadFile = async (file: File, vendor: string) => {
  const form = new FormData();
  form.append("file", file);
  form.append("vendor", vendor);
  const { data } = await apiClient.post("/api/v1/ingest/upload", form);
  return data;
};

// ── Data Sources ──────────────────────────────────────────────────────────────
export const getAllSourcesStatus = async () => {
  const { data } = await apiClient.get("/api/v1/data-sources/status");
  return data;
};

export const startFolderWatcher = async (interval = 15) => {
  const { data } = await apiClient.post("/api/v1/data-sources/folder-watcher/start", null, {
    params: { interval },
  });
  return data;
};

export const stopFolderWatcher = async () => {
  const { data } = await apiClient.post("/api/v1/data-sources/folder-watcher/stop");
  return data;
};

export const startSNMP = async () => {
  const { data } = await apiClient.post("/api/v1/data-sources/snmp/start");
  return data;
};

export const stopSNMP = async () => {
  const { data } = await apiClient.post("/api/v1/data-sources/snmp/stop");
  return data;
};

export const sendSNMPTestTrap = async (
  vendor: string,
  cell_id: string,
  kpis: Record<string, number>
) => {
  const { data } = await apiClient.post("/api/v1/data-sources/snmp/test-trap", {
    vendor,
    cell_id,
    kpis,
  });
  return data;
};

export const startKafkaConsumer = async (topic?: string) => {
  const { data } = await apiClient.post("/api/v1/data-sources/kafka/start", null, {
    params: topic ? { topic } : {},
  });
  return data;
};

export const stopKafkaConsumer = async () => {
  const { data } = await apiClient.post("/api/v1/data-sources/kafka/stop");
  return data;
};

export const startKafkaProducer = async (interval = 30) => {
  const { data } = await apiClient.post("/api/v1/data-sources/kafka/producer/start", null, {
    params: { interval },
  });
  return data;
};

export const stopKafkaProducer = async () => {
  const { data } = await apiClient.post("/api/v1/data-sources/kafka/producer/stop");
  return data;
};

export const sendKafkaMessage = async (cell_id: string, vendor: string) => {
  const { data } = await apiClient.post("/api/v1/data-sources/kafka/send", { cell_id, vendor });
  return data;
};

// ── UERANSIM ──────────────────────────────────────────────────────────────────
export const startUERANSIM = async (interval = 30) => {
  const { data } = await apiClient.post("/api/v1/data-sources/ueransim/start", null, {
    params: { interval },
  });
  return data;
};

export const stopUERANSIM = async () => {
  const { data } = await apiClient.post("/api/v1/data-sources/ueransim/stop");
  return data;
};


// ── Live KPI Simulator ────────────────────────────────────────────────────────
export const startSimulator = async (interval = 30) => {
  const { data } = await apiClient.post("/api/v1/data-sources/simulator/start", null, {
    params: { interval },
  });
  return data;
};

export const stopSimulator = async () => {
  const { data } = await apiClient.post("/api/v1/data-sources/simulator/stop");
  return data;
};

export const getSimulatorStatus = async () => {
  const { data } = await apiClient.get("/api/v1/data-sources/simulator/status");
  return data;
};

// ── Admin ─────────────────────────────────────────────────────────────────────
export const listUsers = async () => {
  const { data } = await apiClient.get("/api/v1/admin/users");
  return data;
};

export const createUser = async (payload: { username: string; full_name?: string; email?: string; password: string; role: string }) => {
  const { data } = await apiClient.post("/api/v1/admin/users", payload);
  return data;
};

export const updateUser = async (username: string, payload: { role?: string; disabled?: boolean; password?: string; full_name?: string }) => {
  const { data } = await apiClient.patch(`/api/v1/admin/users/${username}`, payload);
  return data;
};

export const deleteUser = async (username: string) => {
  const { data } = await apiClient.delete(`/api/v1/admin/users/${username}`);
  return data;
};

export const getAuditLog = async (params?: { page?: number; page_size?: number; username?: string; action?: string }) => {
  const { data } = await apiClient.get("/api/v1/admin/audit-log", { params });
  return data;
};

export const getRetention = async () => {
  const { data } = await apiClient.get("/api/v1/admin/retention");
  return data;
};

export const setRetention = async (hours: number) => {
  const { data } = await apiClient.put("/api/v1/admin/retention", { hours });
  return data;
};

export const generateReport = async (payload?: { period?: string; vendor?: string }) => {
  const { data } = await apiClient.post("/api/v1/admin/reports/generate", payload || {});
  return data;
};

// XHR-based upload with progress tracking (axios doesn't expose upload progress easily)
export const uploadFileWithProgress = (
  file: File,
  vendor: string,
  token: string,
  onProgress: (pct: number) => void,
): Promise<any> =>
  new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("file", file);
    form.append("vendor", vendor);
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/v1/ingest/upload");
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          const raw = JSON.parse(xhr.responseText);
          // unwrap standard envelope if present
          resolve(raw?.data ?? raw);
        } catch { resolve(xhr.responseText); }
      } else {
        try { reject(new Error(JSON.parse(xhr.responseText)?.detail || `HTTP ${xhr.status}`)); }
        catch { reject(new Error(`HTTP ${xhr.status}`)); }
      }
    };
    xhr.onerror = () => reject(new Error("Network error"));
    xhr.send(form);
  });

// ── Grafana ───────────────────────────────────────────────────────────────────
export const listGrafanaDatasources = async () => {
  const { data } = await apiClient.get("/api/v1/grafana/datasources");
  return data;
};

export const listGrafanaAlertRules = async () => {
  const { data } = await apiClient.get("/api/v1/grafana/alert-rules");
  return data;
};

export const createGrafanaAlertRule = async (payload: {
  kpi: string;
  operator: string;
  threshold: number;
  vendor?: string;
  for_minutes?: number;
  title?: string;
}) => {
  const { data } = await apiClient.post("/api/v1/grafana/alert-rules", payload);
  return data;
};

export const deleteGrafanaAlertRule = async (uid: string) => {
  const { data } = await apiClient.delete(`/api/v1/grafana/alert-rules/${uid}`);
  return data;
};

// ── Health ────────────────────────────────────────────────────────────────────
export const getHealthStatus = async () => {
  const { data } = await apiClient.get("/health");
  return data;
};

// ── Demo seed ─────────────────────────────────────────────────────────────────
export const seedDemoData = async (days = 7) => {
  const { data } = await apiClient.post("/api/v1/ingest/seed-demo", { days }, { timeout: 120_000 });
  return data;
};

export const getSlaCompliance = async (weeks = 1) => {
  const { data } = await apiClient.get("/api/v1/grafana/sla", { params: { weeks } });
  return data;
};
