import { useCallback, useState } from "react";
import type { WsAlertEvent } from "./useWebSocket";

function playBeep(severity: string) {
  try {
    const ctx = new (window.AudioContext || (window as any).webkitAudioContext)();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.type = "sine";
    osc.frequency.value = severity === "critical" ? 880 : 660;
    gain.gain.setValueAtTime(0.25, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.5);
    osc.start(ctx.currentTime);
    osc.stop(ctx.currentTime + 0.5);
  } catch {
    // AudioContext not available — silent fail
  }
}

export function useAlertNotifications() {
  const [enabled, setEnabled] = useState(
    () => localStorage.getItem("ran-notifications") === "true"
  );
  const [permission, setPermission] = useState<NotificationPermission>(
    typeof Notification !== "undefined" ? Notification.permission : "denied"
  );

  const requestPermission = useCallback(async (): Promise<NotificationPermission> => {
    if (typeof Notification === "undefined") return "denied";
    const result = await Notification.requestPermission();
    setPermission(result);
    return result;
  }, []);

  const toggle = useCallback(async () => {
    if (!enabled && permission !== "granted") {
      const result = await requestPermission();
      if (result !== "granted") return;
    }
    const next = !enabled;
    setEnabled(next);
    localStorage.setItem("ran-notifications", String(next));
  }, [enabled, permission, requestPermission]);

  const notify = useCallback(
    (event: WsAlertEvent) => {
      if (!enabled) return;
      if (!["critical", "major"].includes(event.severity)) return;
      playBeep(event.severity);
      if (permission === "granted") {
        new Notification(`${event.severity.toUpperCase()}: ${event.rule_name}`, {
          body: `${event.cell_id} (${event.vendor}): ${event.diagnosis}`,
          icon: "/favicon.ico",
          tag: event.alert_id || event.rule_name,
        });
      }
    },
    [enabled, permission]
  );

  return { enabled, permission, toggle, notify };
}
