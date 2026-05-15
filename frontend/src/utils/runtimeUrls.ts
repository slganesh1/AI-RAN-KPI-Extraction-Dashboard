function getBrowserOrigin(): string {
  return typeof window !== "undefined" ? window.location.origin : "";
}

export function getApiOrigin(): string {
  const configured = import.meta.env.VITE_API_URL?.trim();
  if (!configured) return getBrowserOrigin();

  try {
    return new URL(configured, getBrowserOrigin() || undefined).origin;
  } catch {
    return getBrowserOrigin();
  }
}

export function getWebSocketBaseUrl(): string {
  const apiOrigin = getApiOrigin();
  if (!apiOrigin) return "";

  try {
    const url = new URL(apiOrigin);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    return url.origin;
  } catch {
    return apiOrigin;
  }
}

export function getGrafanaBaseUrl(): string {
  const configured = import.meta.env.VITE_GRAFANA_URL?.trim();
  return configured || getBrowserOrigin();
}
