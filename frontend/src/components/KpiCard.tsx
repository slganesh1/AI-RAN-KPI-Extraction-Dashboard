import React from "react";
import { TrendingUp, TrendingDown, Minus } from "lucide-react";
import clsx from "clsx";

interface KpiCardProps {
  label: string;
  value: number | null | undefined;
  unit: string;
  threshold_warning?: number;
  threshold_critical?: number;
  direction?: "higher_is_better" | "lower_is_better";
  trend?: "up" | "down" | "stable";
  vendor?: string;
  className?: string;
}

function getStatus(
  value: number | null | undefined,
  warn: number | undefined,
  crit: number | undefined,
  direction: "higher_is_better" | "lower_is_better"
): "critical" | "warning" | "normal" | "unknown" {
  if (value === null || value === undefined) return "unknown";
  if (direction === "lower_is_better") {
    if (crit !== undefined && value >= crit) return "critical";
    if (warn !== undefined && value >= warn) return "warning";
  } else {
    if (crit !== undefined && value <= crit) return "critical";
    if (warn !== undefined && value <= warn) return "warning";
  }
  return "normal";
}

export default function KpiCard({
  label, value, unit,
  threshold_warning, threshold_critical,
  direction = "lower_is_better",
  trend, vendor, className,
}: KpiCardProps) {
  const status = getStatus(value, threshold_warning, threshold_critical, direction);

  const statusColors = {
    critical: "border-ran-danger/40 bg-ran-danger/5",
    warning:  "border-ran-warning/40 bg-ran-warning/5",
    normal:   "border-ran-border bg-ran-card",
    unknown:  "border-ran-border bg-ran-card",
  };

  const valueColors = {
    critical: "text-ran-danger",
    warning:  "text-ran-warning",
    normal:   "text-ran-success",
    unknown:  "text-ran-muted",
  };

  const TrendIcon = trend === "up" ? TrendingUp : trend === "down" ? TrendingDown : Minus;
  const trendColor = direction === "higher_is_better"
    ? trend === "up" ? "text-ran-success" : trend === "down" ? "text-ran-danger" : "text-ran-muted"
    : trend === "up" ? "text-ran-danger" : trend === "down" ? "text-ran-success" : "text-ran-muted";

  return (
    <div className={clsx(
      "border rounded-xl p-4 transition-all hover:scale-[1.01]",
      statusColors[status],
      status === "critical" && "badge-critical",
      status === "warning" && "badge-major",
      className
    )}>
      <div className="flex items-start justify-between mb-2">
        <p className="text-xs text-ran-muted leading-tight">{label}</p>
        <div className="flex items-center gap-1.5">
          {vendor && (
            <span className="text-[9px] px-1.5 py-0.5 rounded bg-ran-surface border border-ran-border text-ran-muted uppercase">
              {vendor}
            </span>
          )}
          {status !== "unknown" && (
            <span className={clsx(
              "text-[9px] px-1.5 py-0.5 rounded font-medium uppercase",
              status === "critical" && "bg-ran-danger/20 text-ran-danger",
              status === "warning"  && "bg-ran-warning/20 text-ran-warning",
              status === "normal"   && "bg-ran-success/20 text-ran-success",
            )}>
              {status}
            </span>
          )}
        </div>
      </div>

      <div className="flex items-end gap-2">
        <span className={clsx("text-2xl font-bold tabular-nums", valueColors[status])}>
          {value !== null && value !== undefined ? value.toFixed(1) : "—"}
        </span>
        <span className="text-xs text-ran-muted mb-0.5">{unit}</span>
        {trend && (
          <TrendIcon className={clsx("w-4 h-4 mb-0.5 ml-auto", trendColor)} />
        )}
      </div>

      {/* Threshold bar */}
      {value !== null && value !== undefined && threshold_critical !== undefined && (
        <div className="mt-3 h-1 rounded-full bg-ran-surface overflow-hidden">
          <div
            className={clsx(
              "h-full rounded-full transition-all",
              status === "critical" ? "bg-ran-danger" :
              status === "warning"  ? "bg-ran-warning" : "bg-ran-success"
            )}
            style={{
              width: `${Math.min(100, direction === "lower_is_better"
                ? (value / threshold_critical) * 100
                : (threshold_critical / Math.max(value, 0.01)) * 100
              )}%`
            }}
          />
        </div>
      )}
    </div>
  );
}
