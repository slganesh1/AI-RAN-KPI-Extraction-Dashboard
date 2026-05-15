import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  RadarChart, Radar, PolarGrid, PolarAngleAxis, PolarRadiusAxis,
  ResponsiveContainer, Legend, Tooltip,
} from "recharts";
import {
  BarChart2, Bell, CheckCircle, AlertTriangle, Trash2,
  Plus, Loader2, RefreshCw, ExternalLink, ShieldCheck,
} from "lucide-react";
import clsx from "clsx";
import {
  listGrafanaAlertRules, createGrafanaAlertRule, deleteGrafanaAlertRule,
  getSlaCompliance, getNetworkSummary,
} from "../../api/client";
import { getGrafanaBaseUrl } from "../../utils/runtimeUrls";

// ── Helpers ───────────────────────────────────────────────────────────────────

const VENDOR_COLORS: Record<string, string> = {
  ericsson: "#0ea5e9",
  nokia:    "#10b981",
  huawei:   "#f59e0b",
};

const KPI_OPTIONS = [
  { value: "sinr_db",                label: "SINR (dB)" },
  { value: "rsrp_dbm",               label: "RSRP (dBm)" },
  { value: "prb_utilization_pct",    label: "PRB Utilization (%)" },
  { value: "cssr_pct",               label: "CSSR (%)" },
  { value: "drop_call_rate_pct",     label: "Drop Call Rate (%)" },
  { value: "user_throughput_dl_mbps",label: "DL Throughput (Mbps)" },
  { value: "ho_failure_rate_pct",    label: "HO Failure Rate (%)" },
  { value: "volte_mos",              label: "VoLTE MOS" },
];

const OP_OPTIONS = [">", "<", ">=", "<=", "=="];

// Normalize a KPI value to 0–100 for the radar chart
const RADAR_KPIS = [
  {
    key:   "sinr_db",
    label: "SINR",
    norm:  (v: number) => Math.min(100, Math.max(0, (v + 5) / 25 * 100)), // -5…20 dB → 0-100
  },
  {
    key:   "rsrp_dbm",
    label: "RSRP",
    norm:  (v: number) => Math.min(100, Math.max(0, (v + 120) / 50 * 100)), // -120…-70 dBm → 0-100
  },
  {
    key:   "prb_utilization_pct",
    label: "PRB",
    norm:  (v: number) => Math.min(100, Math.max(0, 100 - v)), // lower is better
  },
  {
    key:   "cssr_pct",
    label: "CSSR",
    norm:  (v: number) => Math.min(100, Math.max(0, (v - 90) / 10 * 100)), // 90-100 % → 0-100
  },
  {
    key:   "drop_call_rate_pct",
    label: "Drop Rate",
    norm:  (v: number) => Math.min(100, Math.max(0, (2 - v) / 2 * 100)), // 0-2 % → 100-0
  },
  {
    key:   "user_throughput_dl_mbps",
    label: "Throughput",
    norm:  (v: number) => Math.min(100, Math.max(0, v / 100 * 100)), // 0-100 Mbps → 0-100
  },
];

// ── Sub-tab: Alert Rules (Item 28) ────────────────────────────────────────────

function AlertRulesSubTab() {
  const qc = useQueryClient();
  const grafanaBaseUrl = getGrafanaBaseUrl();
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({
    kpi: "prb_utilization_pct",
    operator: ">",
    threshold: "85",
    vendor: "",
    for_minutes: "5",
    title: "",
  });
  const [formError, setFormError] = useState("");

  const { data: rules, isFetching, refetch } = useQuery({
    queryKey: ["grafana-alert-rules"],
    queryFn: listGrafanaAlertRules,
    retry: false,
  });

  const createMut = useMutation({
    mutationFn: createGrafanaAlertRule,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["grafana-alert-rules"] });
      setShowForm(false);
      setFormError("");
    },
    onError: (e: any) => {
      setFormError(e?.response?.data?.detail || e?.message || "Failed to create rule");
    },
  });

  const deleteMut = useMutation({
    mutationFn: deleteGrafanaAlertRule,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["grafana-alert-rules"] }),
  });

  const ruleList: any[] = Array.isArray(rules) ? rules : [];

  function handleCreate() {
    setFormError("");
    const thresh = parseFloat(form.threshold);
    if (isNaN(thresh)) { setFormError("Threshold must be a number"); return; }
    createMut.mutate({
      kpi:         form.kpi,
      operator:    form.operator,
      threshold:   thresh,
      vendor:      form.vendor || undefined,
      for_minutes: parseInt(form.for_minutes) || 5,
      title:       form.title || undefined,
    });
  }

  const stateColor = (state: string) =>
    state === "Alerting" ? "text-ran-danger" :
    state === "Normal"   ? "text-ran-success" : "text-ran-muted";

  return (
    <div className="space-y-4">
      {/* Header row */}
      <div className="flex items-center justify-between">
        <div>
          <p className="text-xs text-ran-muted">
            Rules are created via the Grafana provisioning API and appear in&nbsp;
            <a href={`${grafanaBaseUrl}/alerting/list`} target="_blank" rel="noopener noreferrer"
               className="text-ran-accent hover:underline inline-flex items-center gap-0.5">
              Grafana Alerting <ExternalLink className="w-2.5 h-2.5" />
            </a>
          </p>
        </div>
        <div className="flex gap-2">
          <button onClick={() => refetch()} disabled={isFetching}
            className="p-1.5 rounded-lg border border-ran-border text-ran-muted hover:text-ran-accent transition-colors">
            <RefreshCw className={clsx("w-3.5 h-3.5", isFetching && "animate-spin")} />
          </button>
          <button
            onClick={() => { setShowForm(!showForm); setFormError(""); }}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-ran-accent text-white text-xs font-medium hover:bg-ran-accent/90 transition-colors"
          >
            <Plus className="w-3.5 h-3.5" /> New Rule
          </button>
        </div>
      </div>

      {/* Create form */}
      {showForm && (
        <div className="bg-ran-surface border border-ran-border rounded-xl p-4 space-y-3">
          <p className="text-xs font-semibold text-ran-text">Create Grafana Alert Rule</p>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[10px] text-ran-muted uppercase tracking-wider">KPI</label>
              <select value={form.kpi} onChange={e => setForm(f => ({ ...f, kpi: e.target.value }))}
                className="mt-1 w-full bg-ran-card border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent">
                {KPI_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            </div>
            <div>
              <label className="text-[10px] text-ran-muted uppercase tracking-wider">Vendor (optional)</label>
              <select value={form.vendor} onChange={e => setForm(f => ({ ...f, vendor: e.target.value }))}
                className="mt-1 w-full bg-ran-card border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent">
                <option value="">All Vendors</option>
                <option value="ericsson">Ericsson</option>
                <option value="nokia">Nokia</option>
                <option value="huawei">Huawei</option>
              </select>
            </div>
            <div>
              <label className="text-[10px] text-ran-muted uppercase tracking-wider">Operator</label>
              <select value={form.operator} onChange={e => setForm(f => ({ ...f, operator: e.target.value }))}
                className="mt-1 w-full bg-ran-card border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent">
                {OP_OPTIONS.map(o => <option key={o} value={o}>{o}</option>)}
              </select>
            </div>
            <div>
              <label className="text-[10px] text-ran-muted uppercase tracking-wider">Threshold</label>
              <input type="number" value={form.threshold}
                onChange={e => setForm(f => ({ ...f, threshold: e.target.value }))}
                className="mt-1 w-full bg-ran-card border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent" />
            </div>
            <div>
              <label className="text-[10px] text-ran-muted uppercase tracking-wider">Alert for (minutes)</label>
              <input type="number" min={1} max={60} value={form.for_minutes}
                onChange={e => setForm(f => ({ ...f, for_minutes: e.target.value }))}
                className="mt-1 w-full bg-ran-card border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent" />
            </div>
            <div>
              <label className="text-[10px] text-ran-muted uppercase tracking-wider">Title (optional)</label>
              <input type="text" value={form.title} placeholder="Auto-generated"
                onChange={e => setForm(f => ({ ...f, title: e.target.value }))}
                className="mt-1 w-full bg-ran-card border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent" />
            </div>
          </div>
          {formError && <p className="text-xs text-ran-danger">{formError}</p>}
          <div className="flex gap-2 pt-1">
            <button onClick={handleCreate} disabled={createMut.isPending}
              className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-ran-accent text-white text-xs font-medium hover:bg-ran-accent/90 disabled:opacity-50 transition-colors">
              {createMut.isPending ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
              Create
            </button>
            <button onClick={() => setShowForm(false)}
              className="px-4 py-2 rounded-lg border border-ran-border text-ran-muted text-xs hover:text-ran-text transition-colors">
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Rules table */}
      {ruleList.length === 0 ? (
        <div className="text-center py-12 text-ran-muted text-sm">
          {isFetching ? (
            <Loader2 className="w-5 h-5 animate-spin mx-auto" />
          ) : (
            <p>No alert rules provisioned yet.<br /><span className="text-[11px]">Create one above or configure directly in Grafana.</span></p>
          )}
        </div>
      ) : (
        <div className="space-y-2">
          {ruleList.map((rule: any) => (
            <div key={rule.uid} className="bg-ran-surface border border-ran-border rounded-xl px-4 py-3 flex items-start gap-3">
              <div className="mt-0.5">
                {rule.state === "Alerting"
                  ? <AlertTriangle className="w-4 h-4 text-ran-danger" />
                  : <CheckCircle className="w-4 h-4 text-ran-success" />}
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-xs font-semibold text-ran-text truncate">{rule.title}</p>
                <div className="flex flex-wrap gap-2 mt-1">
                  <span className="text-[10px] text-ran-muted">Group: {rule.ruleGroup || "—"}</span>
                  <span className="text-[10px] text-ran-muted">For: {rule.for || "—"}</span>
                  {rule.labels?.kpi && <span className="text-[10px] text-ran-muted">KPI: {rule.labels.kpi}</span>}
                  {rule.labels?.vendor && rule.labels.vendor !== "all" && (
                    <span className="text-[10px] text-ran-muted">Vendor: {rule.labels.vendor}</span>
                  )}
                </div>
                <p className={clsx("text-[10px] font-medium mt-1", stateColor(rule.state))}>
                  {rule.state || "Unknown"}
                </p>
              </div>
              <button
                onClick={() => deleteMut.mutate(rule.uid)}
                disabled={deleteMut.isPending}
                className="text-ran-muted hover:text-ran-danger transition-colors flex-shrink-0"
                title="Delete rule"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ── Sub-tab: SLA Dashboard (Item 29) ──────────────────────────────────────────

function SlaSubTab() {
  const [weeks, setWeeks] = useState(1);

  const { data, isFetching, refetch } = useQuery({
    queryKey: ["sla-compliance", weeks],
    queryFn: () => getSlaCompliance(weeks),
    retry: false,
  });
  const sla = data as any;

  const slaTargets = ["cssr_pct", "drop_call_rate_pct"] as const;

  function ComplianceBar({ pct, label }: { pct: number | null; label: string }) {
    if (pct == null) return <span className="text-ran-muted text-xs">No data</span>;
    const color =
      pct >= 99 ? "bg-ran-success" :
      pct >= 95 ? "bg-amber-400" : "bg-ran-danger";
    return (
      <div className="space-y-1">
        <div className="flex justify-between text-[10px]">
          <span className="text-ran-muted">{label}</span>
          <span className={clsx("font-bold", pct >= 99 ? "text-ran-success" : pct >= 95 ? "text-amber-400" : "text-ran-danger")}>
            {pct.toFixed(1)}%
          </span>
        </div>
        <div className="w-full h-2 rounded-full bg-ran-border overflow-hidden">
          <div className={clsx("h-full rounded-full transition-all duration-500", color)} style={{ width: `${pct}%` }} />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <span className="text-xs text-ran-muted">Period:</span>
          {[1, 2, 4].map((w) => (
            <button key={w} onClick={() => setWeeks(w)}
              className={clsx("px-3 py-1 rounded-lg text-xs font-medium transition-colors",
                weeks === w ? "bg-ran-accent text-white" : "border border-ran-border text-ran-muted hover:text-ran-text")}>
              {w === 1 ? "This week" : `${w} weeks`}
            </button>
          ))}
        </div>
        <button onClick={() => refetch()} disabled={isFetching}
          className="p-1.5 rounded-lg border border-ran-border text-ran-muted hover:text-ran-accent transition-colors">
          <RefreshCw className={clsx("w-3.5 h-3.5", isFetching && "animate-spin")} />
        </button>
      </div>

      {/* SLA target legend */}
      <div className="grid grid-cols-2 gap-3">
        {[
          { label: "CSSR SLA",          target: "≥ 95%",  kpi: "cssr_pct",           icon: ShieldCheck, good: true },
          { label: "Drop Call Rate SLA", target: "≤ 1.0%", kpi: "drop_call_rate_pct", icon: ShieldCheck, good: true },
        ].map(({ label, target, icon: Icon }) => (
          <div key={label} className="bg-ran-surface border border-ran-border rounded-xl px-4 py-3 flex items-center gap-3">
            <Icon className="w-4 h-4 text-ran-accent flex-shrink-0" />
            <div>
              <p className="text-xs font-semibold text-ran-text">{label}</p>
              <p className="text-[10px] text-ran-muted">Target: {target}</p>
            </div>
          </div>
        ))}
      </div>

      {/* Per-vendor compliance */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {["ericsson", "nokia", "huawei"].map((vendor) => {
          const vd = sla?.vendors?.[vendor] || {};
          return (
            <div key={vendor} className="bg-ran-card border border-ran-border rounded-xl p-4 space-y-4">
              <div className="flex items-center gap-2">
                <div className="w-2.5 h-2.5 rounded-full" style={{ background: VENDOR_COLORS[vendor] }} />
                <span className="text-sm font-semibold text-ran-text capitalize">{vendor}</span>
              </div>
              {slaTargets.map((field) => {
                const d = vd[field];
                return (
                  <div key={field} className="space-y-2">
                    <ComplianceBar pct={d?.compliance_pct ?? null} label={d?.label || field} />
                    {d?.total_samples > 0 && (
                      <p className="text-[10px] text-ran-muted">
                        {d.compliant_samples}/{d.total_samples} samples compliant
                        {d.avg_value != null && <> · avg {d.avg_value.toFixed(1)}</>}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
          );
        })}
      </div>

      {sla?.computed_at && (
        <p className="text-[10px] text-ran-muted font-mono">
          Computed: {new Date(sla.computed_at).toLocaleString()}
        </p>
      )}
    </div>
  );
}

// ── Sub-tab: Vendor Radar (Item 30) ───────────────────────────────────────────

function RadarSubTab() {
  const { data: _summary, isFetching, refetch } = useQuery({
    queryKey: ["network-summary"],
    queryFn: () => getNetworkSummary(),
    refetchInterval: 60_000,
  });
  const summary = _summary as any;
  const vendorData = summary?.vendors || {};

  // Build normalized radar data
  const radarData = RADAR_KPIS.map(({ key, label, norm }) => {
    const row: Record<string, any> = { kpi: label };
    for (const vendor of ["ericsson", "nokia", "huawei"]) {
      const raw = vendorData[vendor]?.[key];
      row[vendor] = raw != null ? Math.round(norm(raw) * 10) / 10 : null;
    }
    return row;
  });

  // Raw values table
  const rawRows = RADAR_KPIS.map(({ key, label }) => ({
    label,
    ericsson: vendorData["ericsson"]?.[key],
    nokia:    vendorData["nokia"]?.[key],
    huawei:   vendorData["huawei"]?.[key],
  }));

  const CustomRadarTooltip = ({ active, payload }: any) => {
    if (!active || !payload?.length) return null;
    return (
      <div className="bg-ran-card border border-ran-border rounded-lg p-3 text-xs shadow-xl">
        <p className="text-ran-muted mb-2">{payload[0]?.payload?.kpi}</p>
        {payload.map((p: any) => (
          <div key={p.dataKey} className="flex items-center gap-2">
            <div className="w-2 h-2 rounded-full" style={{ background: p.color }} />
            <span className="text-ran-muted capitalize">{p.dataKey}:</span>
            <span className="text-ran-text font-medium">{p.value?.toFixed(1)} / 100</span>
          </div>
        ))}
      </div>
    );
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <p className="text-xs text-ran-muted">
          Values normalized 0–100 for comparison (higher = better for all axes).
          Data from last 1h averages.
        </p>
        <button onClick={() => refetch()} disabled={isFetching}
          className="p-1.5 rounded-lg border border-ran-border text-ran-muted hover:text-ran-accent transition-colors">
          <RefreshCw className={clsx("w-3.5 h-3.5", isFetching && "animate-spin")} />
        </button>
      </div>

      {/* Radar chart */}
      <div className="bg-ran-card border border-ran-border rounded-xl p-6">
        <h3 className="text-sm font-semibold text-ran-text mb-6 text-center">
          Vendor KPI Comparison — Spider Chart
        </h3>
        <ResponsiveContainer width="100%" height={380}>
          <RadarChart data={radarData} margin={{ top: 20, right: 40, bottom: 20, left: 40 }}>
            <PolarGrid stroke="#1e2d45" />
            <PolarAngleAxis
              dataKey="kpi"
              tick={{ fontSize: 11, fill: "#6b7280" }}
            />
            <PolarRadiusAxis
              angle={90}
              domain={[0, 100]}
              tick={{ fontSize: 9, fill: "#6b7280" }}
              tickCount={5}
            />
            <Tooltip content={<CustomRadarTooltip />} />
            <Legend wrapperStyle={{ fontSize: 11, color: "#6b7280", paddingTop: 16 }} />
            {(["ericsson", "nokia", "huawei"] as const).map((vendor) => (
              <Radar
                key={vendor}
                name={vendor.charAt(0).toUpperCase() + vendor.slice(1)}
                dataKey={vendor}
                stroke={VENDOR_COLORS[vendor]}
                fill={VENDOR_COLORS[vendor]}
                fillOpacity={0.12}
                strokeWidth={2}
                dot={{ r: 3, fill: VENDOR_COLORS[vendor] }}
              />
            ))}
          </RadarChart>
        </ResponsiveContainer>
      </div>

      {/* Raw values table */}
      <div className="bg-ran-card border border-ran-border rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-ran-border">
          <p className="text-xs font-semibold text-ran-text">Raw KPI Values (1h avg)</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-ran-border">
                <th className="px-4 py-2 text-left text-ran-muted font-medium">KPI</th>
                {["ericsson", "nokia", "huawei"].map((v) => (
                  <th key={v} className="px-4 py-2 text-center font-medium" style={{ color: VENDOR_COLORS[v] }}>
                    {v.charAt(0).toUpperCase() + v.slice(1)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rawRows.map(({ label, ericsson, nokia, huawei }) => {
                const vals = [ericsson, nokia, huawei].filter((v) => v != null) as number[];
                const best = vals.length ? Math.max(...vals) : null;
                return (
                  <tr key={label} className="border-b border-ran-border/50 hover:bg-ran-surface transition-colors">
                    <td className="px-4 py-2.5 text-ran-muted">{label}</td>
                    {[ericsson, nokia, huawei].map((val, i) => (
                      <td key={i} className={clsx(
                        "px-4 py-2.5 text-center font-mono font-medium",
                        val != null && val === best ? "text-ran-success" : "text-ran-text"
                      )}>
                        {val != null ? val.toFixed(2) : "—"}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

// ── Main Grafana tab ──────────────────────────────────────────────────────────

const SUB_TABS = [
  { id: "rules",  label: "Alert Rules",    icon: Bell },
  { id: "sla",    label: "SLA Dashboard",  icon: ShieldCheck },
  { id: "radar",  label: "Vendor Radar",   icon: BarChart2 },
] as const;

type SubTab = typeof SUB_TABS[number]["id"];

export default function GrafanaTab() {
  const [activeTab, setActiveTab] = useState<SubTab>("radar");
  const grafanaBaseUrl = getGrafanaBaseUrl();

  return (
    <div className="p-6 space-y-6 fade-in">
      {/* Page header */}
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-xl font-bold text-ran-text flex items-center gap-2">
            <BarChart2 className="w-5 h-5 text-ran-accent" />
            Grafana & Observability
          </h1>
          <p className="text-ran-muted text-sm mt-0.5">
            Alert rule management · SLA compliance · Vendor KPI comparison
          </p>
        </div>
        <a
          href={grafanaBaseUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-ran-card border border-ran-border text-ran-muted hover:text-ran-accent hover:border-ran-accent/40 transition-colors"
        >
          <ExternalLink className="w-3.5 h-3.5" /> Open Grafana
        </a>
      </div>

      {/* Sub-tab strip */}
      <div className="flex gap-1 bg-ran-surface border border-ran-border rounded-xl p-1 w-fit">
        {SUB_TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => setActiveTab(id)}
            className={clsx(
              "flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-medium transition-all",
              activeTab === id
                ? "bg-ran-accent text-white shadow-sm"
                : "text-ran-muted hover:text-ran-text hover:bg-ran-card",
            )}
          >
            <Icon className="w-3.5 h-3.5" />
            {label}
          </button>
        ))}
      </div>

      {/* Content */}
      <div>
        {activeTab === "rules" && <AlertRulesSubTab />}
        {activeTab === "sla"   && <SlaSubTab />}
        {activeTab === "radar" && <RadarSubTab />}
      </div>
    </div>
  );
}
