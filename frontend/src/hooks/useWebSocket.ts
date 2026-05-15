/**
 * useWebSocket — connects to the backend real-time event stream.
 *
 * Events emitted by the server:
 *   { type: "kpi",   cell_id, vendor, timestamp, kpis: {...} }
 *   { type: "alert", rule_name, cell_id, vendor, severity, diagnosis, triggered_at, ... }
 *   { type: "ping",  ts }
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuthStore } from "../store/auth";
import { getWebSocketBaseUrl } from "../utils/runtimeUrls";

const RECONNECT_DELAY_MS = 3_000;
const MAX_EVENTS = 100;

export interface WsKpiEvent {
  type: "kpi";
  cell_id: string;
  vendor: string;
  timestamp: string;
  kpis: Record<string, number>;
}

export interface WsAlertEvent {
  type: "alert";
  alert_id?: string;
  rule_name: string;
  cell_id: string;
  vendor: string;
  severity: string;
  diagnosis: string;
  triggered_at?: string;
  recommendations?: string[];
  kpi_values?: Record<string, number>;
}

export interface WsPingEvent {
  type: "ping";
  ts: string;
}

export type WsEvent = WsKpiEvent | WsAlertEvent | WsPingEvent;

interface Options {
  onKpi?: (e: WsKpiEvent) => void;
  onAlert?: (e: WsAlertEvent) => void;
  enabled?: boolean;
}

export function useWebSocket(options: Options = {}) {
  const token = useAuthStore((s) => s.token);
  const [connected, setConnected] = useState(false);
  const [events, setEvents] = useState<WsEvent[]>([]);
  const [lastKpi, setLastKpi] = useState<WsKpiEvent | null>(null);
  const [lastAlert, setLastAlert] = useState<WsAlertEvent | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout>>();
  const optionsRef = useRef(options);
  optionsRef.current = options;

  const connect = useCallback(() => {
    if (!token) return;
    if (wsRef.current?.readyState === WebSocket.OPEN) return;

    const url = `${getWebSocketBaseUrl()}/api/ws/events?token=${encodeURIComponent(token)}`;
    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => setConnected(true);

    ws.onclose = () => {
      setConnected(false);
      timerRef.current = setTimeout(connect, RECONNECT_DELAY_MS);
    };

    ws.onerror = () => ws.close();

    ws.onmessage = (e) => {
      try {
        const event: WsEvent = JSON.parse(e.data as string);
        if (event.type === "ping") return;

        setEvents((prev) => [event, ...prev].slice(0, MAX_EVENTS));

        if (event.type === "kpi") {
          setLastKpi(event);
          optionsRef.current.onKpi?.(event);
        } else if (event.type === "alert") {
          setLastAlert(event);
          optionsRef.current.onAlert?.(event);
        }
      } catch {
        // ignore malformed frames
      }
    };
  }, [token]);

  useEffect(() => {
    if (options.enabled === false) return;
    connect();
    return () => {
      clearTimeout(timerRef.current);
      wsRef.current?.close();
    };
  }, [connect, options.enabled]);

  const kpiEvents = events.filter((e): e is WsKpiEvent => e.type === "kpi");
  const alertEvents = events.filter((e): e is WsAlertEvent => e.type === "alert");

  return { connected, events, kpiEvents, alertEvents, lastKpi, lastAlert };
}
