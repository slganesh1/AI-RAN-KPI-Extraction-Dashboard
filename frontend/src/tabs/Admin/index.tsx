import React, { useState, useCallback, useRef } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Shield, Users, ScrollText, Database, BookOpen, FileBarChart2,
  Plus, Trash2, Edit3, Check, X, ChevronDown, RefreshCw, Download,
  Printer, Clock, AlertTriangle, Play, Copy, ExternalLink, ChevronRight,
} from "lucide-react";
import { format } from "date-fns";
import {
  listUsers, createUser, updateUser, deleteUser,
  getAuditLog, getRetention, setRetention, generateReport,
} from "../../api/client";
import { useAuthStore } from "../../store/auth";
import { Pagination } from "../../components/Pagination";
import clsx from "clsx";

// ── Types ─────────────────────────────────────────────────────────────────────

type SubTab = "users" | "audit" | "retention" | "apidocs" | "reports";

interface UserRow {
  username:  string;
  full_name: string;
  email:     string;
  role:      string;
  disabled:  boolean;
}

// ── Constants ─────────────────────────────────────────────────────────────────

const ROLE_COLORS: Record<string, string> = {
  admin:    "bg-ran-danger/10 border-ran-danger/20 text-ran-danger",
  engineer: "bg-ran-accent/10 border-ran-accent/20 text-ran-accent",
  viewer:   "bg-ran-muted/10 border-ran-border text-ran-muted",
};

const SUB_TABS: { id: SubTab; label: string; icon: React.FC<any> }[] = [
  { id: "users",     label: "Users",      icon: Users },
  { id: "audit",     label: "Audit Log",  icon: ScrollText },
  { id: "retention", label: "Retention",  icon: Database },
  { id: "apidocs",   label: "API Docs",   icon: BookOpen },
  { id: "reports",   label: "Reports",    icon: FileBarChart2 },
];

function safeTs(ts: string) {
  try { return format(new Date(ts), "HH:mm · dd MMM yy"); } catch { return ts; }
}

// ── UsersSubTab ───────────────────────────────────────────────────────────────

function UsersSubTab() {
  const qc = useQueryClient();
  const [form,    setForm]    = useState<Partial<UserRow & { password: string }>>({ role: "viewer" });
  const [editing, setEditing] = useState<string | null>(null);
  const [editRow, setEditRow] = useState<Partial<UserRow & { password: string }>>({});
  const [showForm, setShowForm] = useState(false);

  const { data: usersRaw, isLoading } = useQuery({
    queryKey: ["admin-users"],
    queryFn: listUsers,
  });

  const users: UserRow[] = Array.isArray(usersRaw) ? usersRaw as any : [];

  const createMut = useMutation({
    mutationFn: createUser,
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin-users"] }); setForm({ role: "viewer" }); setShowForm(false); },
  });

  const updateMut = useMutation({
    mutationFn: ({ username, payload }: { username: string; payload: any }) => updateUser(username, payload),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin-users"] }); setEditing(null); },
  });

  const deleteMut = useMutation({
    mutationFn: deleteUser,
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-users"] }),
  });

  function handleCreate() {
    if (!form.username?.trim() || !form.password?.trim()) return;
    createMut.mutate({ username: form.username, full_name: form.full_name, email: form.email, password: form.password!, role: form.role || "viewer" });
  }

  function startEdit(user: UserRow) {
    setEditing(user.username);
    setEditRow({ role: user.role, disabled: user.disabled, password: "" });
  }

  function saveEdit(username: string) {
    const payload: any = {};
    if (editRow.role) payload.role = editRow.role;
    if (editRow.disabled !== undefined) payload.disabled = editRow.disabled;
    if (editRow.password) payload.password = editRow.password;
    updateMut.mutate({ username, payload });
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <p className="text-xs text-ran-muted">{users.length} users · Changes apply immediately (in-memory; persist by editing backend/api/auth.py)</p>
        <button onClick={() => setShowForm((p) => !p)}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-ran-accent text-white text-xs font-medium hover:bg-ran-accent/90 transition-colors">
          <Plus className="w-3.5 h-3.5" />Add User
        </button>
      </div>

      {/* Add form */}
      {showForm && (
        <div className="bg-ran-card border border-ran-border rounded-xl p-4 space-y-3">
          <h3 className="text-xs font-semibold text-ran-muted uppercase tracking-wider">New User</h3>
          <div className="grid grid-cols-2 gap-3">
            <input placeholder="Username" value={form.username || ""} onChange={(e) => setForm((f) => ({ ...f, username: e.target.value }))}
              className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent/50" />
            <input placeholder="Full name" value={form.full_name || ""} onChange={(e) => setForm((f) => ({ ...f, full_name: e.target.value }))}
              className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent/50" />
            <input placeholder="Email" value={form.email || ""} onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
              className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent/50" />
            <input type="password" placeholder="Password" value={form.password || ""} onChange={(e) => setForm((f) => ({ ...f, password: e.target.value }))}
              className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent/50" />
            <select value={form.role} onChange={(e) => setForm((f) => ({ ...f, role: e.target.value }))}
              className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent/50">
              <option value="viewer">Viewer (read-only)</option>
              <option value="engineer">Engineer</option>
              <option value="admin">Admin</option>
            </select>
            <button onClick={handleCreate} disabled={!form.username?.trim() || !form.password?.trim() || createMut.isPending}
              className="flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-ran-accent text-white text-xs font-medium hover:bg-ran-accent/90 transition-colors disabled:opacity-40">
              {createMut.isPending ? "Creating…" : "Create User"}
            </button>
          </div>
          {createMut.isError && <p className="text-xs text-ran-danger">{(createMut.error as any)?.response?.data?.detail || "Failed"}</p>}
        </div>
      )}

      {/* Users table */}
      <div className="bg-ran-card border border-ran-border rounded-xl overflow-hidden">
        {isLoading ? (
          <div className="p-6 space-y-3">{[...Array(3)].map((_, i) => <div key={i} className="h-10 rounded bg-ran-surface animate-pulse" />)}</div>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-ran-border text-ran-muted text-left">
                <th className="px-4 py-3">Username</th>
                <th className="px-4 py-3">Full Name</th>
                <th className="px-4 py-3">Email</th>
                <th className="px-4 py-3">Role</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ran-border/50">
              {users.map((user) => (
                <tr key={user.username} className="hover:bg-ran-surface/30 transition-colors">
                  <td className="px-4 py-3 font-mono font-medium text-ran-text">{user.username}</td>
                  <td className="px-4 py-3 text-ran-muted">{user.full_name}</td>
                  <td className="px-4 py-3 text-ran-muted">{user.email}</td>
                  <td className="px-4 py-3">
                    {editing === user.username ? (
                      <select value={editRow.role || user.role} onChange={(e) => setEditRow((r) => ({ ...r, role: e.target.value }))}
                        className="bg-ran-surface border border-ran-border rounded px-2 py-1 text-[11px] text-ran-text focus:outline-none">
                        <option value="viewer">Viewer</option>
                        <option value="engineer">Engineer</option>
                        <option value="admin">Admin</option>
                      </select>
                    ) : (
                      <span className={clsx("text-[10px] px-1.5 py-0.5 rounded border", ROLE_COLORS[user.role] || ROLE_COLORS.viewer)}>
                        {user.role}
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    {editing === user.username ? (
                      <button onClick={() => setEditRow((r) => ({ ...r, disabled: !r.disabled }))}
                        className={clsx("text-[10px] px-2 py-1 rounded border transition-colors",
                          editRow.disabled ? "bg-ran-danger/10 border-ran-danger/20 text-ran-danger" : "bg-ran-success/10 border-ran-success/20 text-ran-success")}>
                        {editRow.disabled ? "Disabled" : "Active"}
                      </button>
                    ) : (
                      <span className={clsx("text-[10px] px-1.5 py-0.5 rounded",
                        user.disabled ? "text-ran-danger" : "text-ran-success")}>
                        {user.disabled ? "Disabled" : "Active"}
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    {editing === user.username ? (
                      <div className="flex items-center gap-1">
                        <input type="password" placeholder="New password (opt)" value={editRow.password || ""}
                          onChange={(e) => setEditRow((r) => ({ ...r, password: e.target.value }))}
                          className="w-28 bg-ran-surface border border-ran-border rounded px-2 py-1 text-[11px] text-ran-text placeholder-ran-muted focus:outline-none" />
                        <button onClick={() => saveEdit(user.username)}
                          className="p-1 rounded text-ran-success hover:bg-ran-success/10 transition-colors"><Check className="w-3.5 h-3.5" /></button>
                        <button onClick={() => setEditing(null)}
                          className="p-1 rounded text-ran-muted hover:bg-ran-surface transition-colors"><X className="w-3.5 h-3.5" /></button>
                      </div>
                    ) : (
                      <div className="flex items-center gap-1">
                        <button onClick={() => startEdit(user)}
                          className="p-1.5 rounded text-ran-muted hover:text-ran-accent hover:bg-ran-accent/10 transition-colors">
                          <Edit3 className="w-3.5 h-3.5" />
                        </button>
                        <button onClick={() => deleteMut.mutate(user.username)} disabled={user.username === "admin"}
                          className="p-1.5 rounded text-ran-muted hover:text-ran-danger hover:bg-ran-danger/10 transition-colors disabled:opacity-30 disabled:cursor-not-allowed">
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

// ── AuditSubTab ───────────────────────────────────────────────────────────────

const ACTION_COLORS: Record<string, string> = {
  "user.create":      "text-ran-success",
  "user.update":      "text-ran-accent",
  "user.delete":      "text-ran-danger",
  "retention.update": "text-ran-warning",
  "report.generate":  "text-ran-muted",
  "rca.analyze":      "text-indigo-400",
  "ingest.upload":    "text-sky-400",
};

function AuditSubTab() {
  const [page,     setPage]     = useState(1);
  const [uFilter,  setUFilter]  = useState("");
  const [aFilter,  setAFilter]  = useState("");

  const { data: logRaw, isLoading, refetch } = useQuery({
    queryKey: ["audit-log", page, uFilter, aFilter],
    queryFn: () => getAuditLog({ page, page_size: 50, username: uFilter || undefined, action: aFilter || undefined }),
    staleTime: 10_000,
  });

  const log = logRaw as any;
  const items: any[] = log?.items ?? [];
  const pagination = log?.pagination ?? {};
  const totalPages = pagination.total_pages ?? 1;
  const total      = pagination.total ?? items.length;

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3 flex-wrap">
        <input placeholder="Filter by user" value={uFilter} onChange={(e) => { setUFilter(e.target.value); setPage(1); }}
          className="bg-ran-surface border border-ran-border rounded-lg px-3 py-1.5 text-xs text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent/50 w-40" />
        <input placeholder="Filter by action" value={aFilter} onChange={(e) => { setAFilter(e.target.value); setPage(1); }}
          className="bg-ran-surface border border-ran-border rounded-lg px-3 py-1.5 text-xs text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent/50 w-40" />
        <button onClick={() => refetch()}
          className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-ran-border text-xs text-ran-muted hover:text-ran-text transition-colors">
          <RefreshCw className="w-3 h-3" />Refresh
        </button>
        <span className="text-xs text-ran-muted ml-auto">{total} entries</span>
      </div>

      <div className="bg-ran-card border border-ran-border rounded-xl overflow-hidden">
        {isLoading ? (
          <div className="p-4 space-y-2">{[...Array(5)].map((_, i) => <div key={i} className="h-8 rounded bg-ran-surface animate-pulse" />)}</div>
        ) : items.length === 0 ? (
          <div className="py-12 text-center text-ran-muted text-sm">No audit log entries yet.</div>
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-ran-border text-ran-muted text-left">
                <th className="px-4 py-2.5">Time</th>
                <th className="px-4 py-2.5">User</th>
                <th className="px-4 py-2.5">Action</th>
                <th className="px-4 py-2.5">Resource</th>
                <th className="px-4 py-2.5">Details</th>
                <th className="px-4 py-2.5">IP</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ran-border/50">
              {items.map((row) => (
                <tr key={row.id} className="hover:bg-ran-surface/30 transition-colors">
                  <td className="px-4 py-2.5 font-mono text-ran-muted whitespace-nowrap">{safeTs(row.ts)}</td>
                  <td className="px-4 py-2.5 font-mono text-ran-text">{row.username}</td>
                  <td className={clsx("px-4 py-2.5 font-mono font-medium", ACTION_COLORS[row.action] || "text-ran-text")}>{row.action}</td>
                  <td className="px-4 py-2.5 text-ran-muted font-mono">{row.resource || "—"}</td>
                  <td className="px-4 py-2.5 text-ran-muted max-w-xs truncate">
                    {row.details && Object.keys(row.details).length > 0
                      ? Object.entries(row.details).map(([k, v]) => `${k}=${v}`).join(", ")
                      : "—"}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-ran-muted">{row.ip_address || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <Pagination page={page} totalPages={totalPages} total={total} onPageChange={setPage} />
    </div>
  );
}

// ── RetentionSubTab ───────────────────────────────────────────────────────────

const PRESETS = [
  { label: "7 days",    hours: 168 },
  { label: "30 days",   hours: 720 },
  { label: "90 days",   hours: 2160 },
  { label: "1 year",    hours: 8760 },
  { label: "Infinite",  hours: 0 },
];

function RetentionSubTab() {
  const qc = useQueryClient();
  const [hours, setHours] = useState<number | "">("");
  const [saved, setSaved] = useState(false);

  const { data: retentionRaw, isLoading } = useQuery({
    queryKey: ["retention"],
    queryFn: getRetention,
  });

  const retention = retentionRaw as any;

  const setMut = useMutation({
    mutationFn: (h: number) => setRetention(h),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["retention"] });
      setSaved(true);
      setTimeout(() => setSaved(false), 2500);
    },
  });

  function handleApply() {
    if (hours === "") return;
    setMut.mutate(Number(hours));
  }

  return (
    <div className="space-y-6 max-w-lg">
      <div>
        <h2 className="text-sm font-semibold text-ran-text">InfluxDB Data Retention</h2>
        <p className="text-xs text-ran-muted mt-0.5">
          Controls how long KPI time-series data is kept in InfluxDB before automatic deletion.
          Shorter retention reduces storage but limits historical analysis.
        </p>
      </div>

      {/* Current policy */}
      <div className="bg-ran-card border border-ran-border rounded-xl p-4">
        <p className="text-[10px] text-ran-muted uppercase tracking-wider mb-3">Current Policy</p>
        {isLoading ? (
          <div className="h-8 w-48 rounded bg-ran-surface animate-pulse" />
        ) : retention?.error ? (
          <p className="text-xs text-ran-danger flex items-center gap-1.5"><AlertTriangle className="w-3.5 h-3.5" />{retention.error}</p>
        ) : (
          <div className="flex items-center gap-3">
            <Database className="w-5 h-5 text-ran-accent" />
            <div>
              <p className="text-lg font-bold text-ran-text">
                {retention?.infinite || retention?.retention_hours === 0
                  ? "Infinite (no expiry)"
                  : retention?.retention_days
                  ? `${retention.retention_days} days`
                  : retention?.retention_hours
                  ? `${retention.retention_hours} hours`
                  : "—"}
              </p>
              <p className="text-[11px] text-ran-muted">Bucket: {retention?.bucket || "ran_kpi"}</p>
            </div>
          </div>
        )}
      </div>

      {/* Presets */}
      <div>
        <p className="text-xs text-ran-muted mb-2">Quick presets</p>
        <div className="flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <button key={p.label} onClick={() => setHours(p.hours)}
              className={clsx("px-3 py-1.5 rounded-lg border text-xs transition-colors",
                hours === p.hours
                  ? "bg-ran-accent/10 border-ran-accent/30 text-ran-accent"
                  : "bg-ran-surface border-ran-border text-ran-muted hover:text-ran-text")}>
              {p.label}
            </button>
          ))}
        </div>
      </div>

      {/* Custom input */}
      <div className="flex items-center gap-3">
        <input
          type="number"
          min={0}
          placeholder="Custom hours (0 = infinite)"
          value={hours}
          onChange={(e) => setHours(e.target.value === "" ? "" : Number(e.target.value))}
          className="flex-1 bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-sm text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent/50"
        />
        <span className="text-xs text-ran-muted">hours</span>
      </div>

      <button onClick={handleApply} disabled={hours === "" || setMut.isPending}
        className={clsx("flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors",
          saved
            ? "bg-ran-success/15 border border-ran-success/30 text-ran-success"
            : "bg-ran-accent text-white hover:bg-ran-accent/90 disabled:opacity-40 disabled:cursor-not-allowed")}>
        {setMut.isPending ? <><RefreshCw className="w-4 h-4 animate-spin" />Applying…</> : saved ? <><Check className="w-4 h-4" />Applied!</> : "Apply Policy"}
      </button>

      {setMut.isError && <p className="text-xs text-ran-danger">{(setMut.error as any)?.response?.data?.detail || "Failed to update retention"}</p>}

      <div className="bg-ran-warning/5 border border-ran-warning/20 rounded-xl px-4 py-3 text-xs text-ran-muted">
        <strong className="text-ran-warning">Note:</strong> Setting a shorter retention will immediately delete data older than the configured period.
        This action cannot be undone.
      </div>
    </div>
  );
}

// ── ApiDocsSubTab — live API Explorer ─────────────────────────────────────────

const METHOD_COLORS: Record<string, string> = {
  get:    "bg-sky-500/20 text-sky-400 border-sky-500/30",
  post:   "bg-emerald-500/20 text-emerald-400 border-emerald-500/30",
  put:    "bg-amber-500/20 text-amber-400 border-amber-500/30",
  patch:  "bg-purple-500/20 text-purple-400 border-purple-500/30",
  delete: "bg-red-500/20 text-red-400 border-red-500/30",
};

interface TryItState {
  path: string; method: string;
  params: Record<string, string>;
  body: string;
  response: string | null;
  status: number | null;
  loading: boolean;
}

function EndpointRow({
  path, method, op, token,
}: {
  path: string; method: string; op: any; token: string;
}) {
  const [open, setOpen]     = useState(false);
  const [tryIt, setTryIt]   = useState<TryItState>({
    path, method, params: {}, body: "", response: null, status: null, loading: false,
  });
  const [copied, setCopied] = useState(false);

  const pathParams  = (op.parameters || []).filter((p: any) => p.in === "path");
  const queryParams = (op.parameters || []).filter((p: any) => p.in === "query");
  const hasBody     = ["post", "put", "patch"].includes(method);

  // Build example body from schema
  const bodySchema = op.requestBody?.content?.["application/json"]?.schema;

  function buildUrl() {
    let url = tryIt.path;
    for (const [k, v] of Object.entries(tryIt.params)) {
      if (v) url = url.replace(`{${k}}`, encodeURIComponent(v));
    }
    const qp = queryParams
      .filter((p: any) => tryIt.params[p.name])
      .map((p: any) => `${p.name}=${encodeURIComponent(tryIt.params[p.name])}`)
      .join("&");
    return qp ? `${url}?${qp}` : url;
  }

  async function execute() {
    setTryIt(s => ({ ...s, loading: true, response: null, status: null }));
    const url = buildUrl();
    try {
      const opts: RequestInit = {
        method: method.toUpperCase(),
        headers: {
          "Authorization": `Bearer ${token}`,
          "Content-Type":  "application/json",
        },
      };
      if (hasBody && tryIt.body.trim()) {
        opts.body = tryIt.body;
      }
      const res = await fetch(url, opts);
      const text = await res.text();
      let pretty = text;
      try { pretty = JSON.stringify(JSON.parse(text), null, 2); } catch {}
      setTryIt(s => ({ ...s, response: pretty, status: res.status, loading: false }));
    } catch (e: any) {
      setTryIt(s => ({ ...s, response: e.message, status: 0, loading: false }));
    }
  }

  function copyCurl() {
    const url = buildUrl();
    const bodyFlag = hasBody && tryIt.body.trim() ? ` -d '${tryIt.body}'` : "";
    const cmd = `curl -s -H "Authorization: Bearer ${token}" -X ${method.toUpperCase()} "${window.location.origin}${url}"${bodyFlag}`;
    navigator.clipboard.writeText(cmd);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <div className={clsx("border rounded-xl overflow-hidden transition-all", open ? "border-ran-accent/30" : "border-ran-border")}>
      {/* Summary row */}
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center gap-3 px-4 py-3 hover:bg-ran-surface transition-colors text-left"
      >
        <span className={clsx("text-[10px] font-bold px-2 py-0.5 rounded border uppercase tracking-wider flex-shrink-0 w-14 text-center",
          METHOD_COLORS[method] || "bg-ran-card text-ran-muted border-ran-border")}>
          {method}
        </span>
        <code className="text-xs text-ran-accent font-mono flex-1 truncate">{path}</code>
        <span className="text-xs text-ran-muted truncate max-w-xs hidden md:block">{op.summary || ""}</span>
        <ChevronRight className={clsx("w-3.5 h-3.5 text-ran-muted flex-shrink-0 transition-transform", open && "rotate-90")} />
      </button>

      {/* Expanded panel */}
      {open && (
        <div className="border-t border-ran-border bg-ran-surface px-4 py-4 space-y-4">
          {op.description && (
            <p className="text-xs text-ran-muted">{op.description}</p>
          )}

          {/* Parameters */}
          {(pathParams.length > 0 || queryParams.length > 0) && (
            <div className="space-y-2">
              <p className="text-[10px] uppercase tracking-wider text-ran-muted font-semibold">Parameters</p>
              <div className="grid grid-cols-1 gap-2">
                {[...pathParams, ...queryParams].map((p: any) => (
                  <div key={p.name} className="flex items-center gap-3">
                    <span className="text-[10px] w-16 flex-shrink-0 font-mono text-ran-muted">
                      {p.in === "path" ? "path" : "query"}
                    </span>
                    <code className="text-[10px] text-ran-accent w-36 flex-shrink-0">{p.name}</code>
                    <input
                      type="text"
                      placeholder={p.schema?.default?.toString() ?? p.description ?? "—"}
                      value={tryIt.params[p.name] || ""}
                      onChange={e => setTryIt(s => ({ ...s, params: { ...s.params, [p.name]: e.target.value } }))}
                      className="flex-1 bg-ran-card border border-ran-border rounded px-2 py-1 text-xs text-ran-text font-mono focus:outline-none focus:border-ran-accent"
                    />
                    {p.required && <span className="text-[9px] text-ran-danger flex-shrink-0">required</span>}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Request body */}
          {hasBody && (
            <div className="space-y-1.5">
              <p className="text-[10px] uppercase tracking-wider text-ran-muted font-semibold">Request Body (JSON)</p>
              <textarea
                rows={4}
                value={tryIt.body}
                onChange={e => setTryIt(s => ({ ...s, body: e.target.value }))}
                placeholder={bodySchema ? JSON.stringify(
                  Object.fromEntries(Object.entries(bodySchema.properties || {}).map(([k, v]: any) => [k, v.default ?? v.example ?? ""])),
                  null, 2
                ) : "{}"}
                className="w-full bg-ran-card border border-ran-border rounded-lg px-3 py-2 text-xs font-mono text-ran-text focus:outline-none focus:border-ran-accent resize-y"
              />
            </div>
          )}

          {/* Actions */}
          <div className="flex items-center gap-2">
            <button
              onClick={execute}
              disabled={tryIt.loading}
              className="flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-ran-accent text-white text-xs font-medium hover:bg-ran-accent/90 disabled:opacity-50 transition-colors"
            >
              <Play className="w-3 h-3" />
              {tryIt.loading ? "Running…" : "Send"}
            </button>
            <button
              onClick={copyCurl}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-ran-border text-ran-muted text-xs hover:text-ran-text transition-colors"
            >
              <Copy className="w-3 h-3" />
              {copied ? "Copied!" : "Copy cURL"}
            </button>
            <code className="text-[10px] text-ran-muted font-mono truncate flex-1 hidden lg:block">{buildUrl()}</code>
          </div>

          {/* Response */}
          {tryIt.response !== null && (
            <div className="space-y-1.5">
              <div className="flex items-center gap-2">
                <p className="text-[10px] uppercase tracking-wider text-ran-muted font-semibold">Response</p>
                <span className={clsx("text-[10px] font-bold px-1.5 py-0.5 rounded",
                  tryIt.status && tryIt.status < 300 ? "bg-ran-success/20 text-ran-success" :
                  tryIt.status && tryIt.status < 500 ? "bg-amber-500/20 text-amber-400" :
                  "bg-ran-danger/20 text-ran-danger"
                )}>
                  {tryIt.status}
                </span>
              </div>
              <pre className="bg-ran-card border border-ran-border rounded-lg px-3 py-2 text-[10px] font-mono text-ran-text overflow-auto max-h-64 whitespace-pre-wrap">
                {tryIt.response}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function ApiDocsSubTab() {
  const { token } = useAuthStore();
  const [search, setSearch] = useState("");
  const [openTag, setOpenTag] = useState<string | null>(null);

  const { data: spec, isFetching, refetch } = useQuery({
    queryKey: ["openapi-spec"],
    queryFn:  async () => {
      const r = await fetch("/api/openapi.json", {
        headers: { Authorization: `Bearer ${token}` },
      });
      return r.json();
    },
    staleTime: 5 * 60_000,
  });

  // Group paths by first tag (skip legacy routes that duplicate v1)
  const groups: Record<string, { path: string; method: string; op: any }[]> = {};
  if (spec?.paths) {
    for (const [path, methods] of Object.entries(spec.paths as Record<string, any>)) {
      if (!path.startsWith("/api/v1/") && !path.startsWith("/api/ws/") && path !== "/health") continue;
      for (const [method, op] of Object.entries(methods)) {
        if (["parameters"].includes(method)) continue;
        const tag: string = (op as any).tags?.[0] ?? "Other";
        if (!groups[tag]) groups[tag] = [];
        groups[tag].push({ path, method, op: op as any });
      }
    }
  }

  const filteredGroups = Object.entries(groups).map(([tag, eps]) => ({
    tag,
    eps: eps.filter(({ path, op }) =>
      !search ||
      path.toLowerCase().includes(search.toLowerCase()) ||
      (op.summary || "").toLowerCase().includes(search.toLowerCase())
    ),
  })).filter(g => g.eps.length > 0);

  const totalEndpoints = Object.values(groups).reduce((n, eps) => n + eps.length, 0);

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-ran-text">API Explorer</h2>
          <p className="text-xs text-ran-muted mt-0.5">
            {totalEndpoints} endpoints · your auth token is pre-loaded · click any endpoint to try it live
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button onClick={() => refetch()} disabled={isFetching}
            className="p-1.5 rounded-lg border border-ran-border text-ran-muted hover:text-ran-accent transition-colors">
            <RefreshCw className={clsx("w-3.5 h-3.5", isFetching && "animate-spin")} />
          </button>
          <a href="/api/docs" target="_blank" rel="noopener noreferrer"
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-ran-border text-xs text-ran-muted hover:text-ran-accent hover:border-ran-accent/30 transition-colors">
            <ExternalLink className="w-3.5 h-3.5" /> Swagger UI
          </a>
        </div>
      </div>

      {/* Auth notice */}
      <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-ran-success/10 border border-ran-success/20 text-xs text-ran-success">
        <Check className="w-3.5 h-3.5 flex-shrink-0" />
        Authenticated as <strong>{useAuthStore.getState().user?.username}</strong> — all requests include your JWT automatically
      </div>

      {/* Search */}
      <input
        type="text"
        placeholder="Filter endpoints… (e.g. /kpi, alert, predict)"
        value={search}
        onChange={e => setSearch(e.target.value)}
        className="w-full bg-ran-card border border-ran-border rounded-xl px-4 py-2.5 text-xs text-ran-text focus:outline-none focus:border-ran-accent"
      />

      {/* Endpoint groups */}
      {isFetching && !spec && (
        <div className="text-center py-8 text-ran-muted text-xs">Loading OpenAPI spec…</div>
      )}
      <div className="space-y-3">
        {filteredGroups.map(({ tag, eps }) => (
          <div key={tag} className="bg-ran-card border border-ran-border rounded-xl overflow-hidden">
            <button
              onClick={() => setOpenTag(openTag === tag ? null : tag)}
              className="w-full flex items-center justify-between px-4 py-3 hover:bg-ran-surface transition-colors"
            >
              <div className="flex items-center gap-3">
                <span className="text-xs font-semibold text-ran-text">{tag.replace("v1 · ", "")}</span>
                <span className="text-[10px] text-ran-muted">{eps.length} endpoint{eps.length !== 1 ? "s" : ""}</span>
              </div>
              <ChevronDown className={clsx("w-3.5 h-3.5 text-ran-muted transition-transform", openTag === tag && "rotate-180")} />
            </button>
            {(openTag === tag || !!search) && (
              <div className="border-t border-ran-border divide-y divide-ran-border/50">
                {eps.map(({ path, method, op }) => (
                  <EndpointRow key={`${method}:${path}`} path={path} method={method} op={op} token={token || ""} />
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

// ── ReportsSubTab ─────────────────────────────────────────────────────────────

function ReportView({ report }: { report: any }) {
  const vendor = report.vendor_filter === "all" ? "All vendors" : report.vendor_filter;
  const bySev  = report.alert_stats?.by_severity || {};

  const printReport = () => {
    const w = window.open("", "_blank");
    if (!w) return;
    const html = `<!DOCTYPE html><html><head><title>KPI Report ${report.report_id}</title>
<style>
  body { font-family: sans-serif; padding: 32px; color: #111; }
  h1 { font-size: 1.5rem; margin-bottom: 4px; }
  .meta { color: #666; font-size: 0.85rem; margin-bottom: 24px; }
  table { border-collapse: collapse; width: 100%; margin-bottom: 24px; }
  th, td { border: 1px solid #ddd; padding: 8px 12px; text-align: left; font-size: 0.85rem; }
  th { background: #f5f5f5; }
  h2 { font-size: 1.1rem; margin: 24px 0 8px; }
  .badge { display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.75rem; }
  .critical { background: #fee2e2; color: #dc2626; }
  .major    { background: #fef3c7; color: #d97706; }
  .minor    { background: #dbeafe; color: #2563eb; }
</style></head><body>
<h1>AI-RAN KPI Report</h1>
<div class="meta">
  ID: ${report.report_id} &nbsp;·&nbsp;
  Period: ${report.period} &nbsp;·&nbsp;
  Vendor: ${vendor} &nbsp;·&nbsp;
  Generated: ${new Date(report.generated_at).toLocaleString()} by ${report.generated_by}
</div>

<h2>Alert Summary</h2>
<table>
  <tr><th>Severity</th><th>Count</th></tr>
  ${Object.entries(bySev).map(([s, c]) => `<tr><td><span class="badge ${s}">${s}</span></td><td>${c}</td></tr>`).join("")}
  <tr><th>Last 24h total</th><td>${report.alert_stats?.last_24h ?? "—"}</td></tr>
</table>

${report.alert_breakdown?.length > 0 ? `
<h2>Top Alert Rules</h2>
<table>
  <tr><th>Rule</th><th>Count</th></tr>
  ${report.alert_breakdown.map((r: any) => `<tr><td>${r.rule}</td><td>${r.count}</td></tr>`).join("")}
</table>` : ""}

${report.worst_cells?.length > 0 ? `
<h2>Worst 5 Cells (SINR)</h2>
<table>
  <tr><th>Cell ID</th><th>Vendor</th><th>SINR (dB)</th></tr>
  ${report.worst_cells.map((c: any) => `<tr><td>${c.cell_id}</td><td>${c.vendor}</td><td>${c.avg_value?.toFixed(2) ?? "—"}</td></tr>`).join("")}
</table>` : ""}

<p style="color:#999;font-size:0.75rem;margin-top:32px">Generated by AI-RAN KPI Dashboard</p>
</body></html>`;
    w.document.write(html);
    w.document.close();
    w.print();
  };

  return (
    <div className="bg-ran-card border border-ran-border rounded-xl p-5 space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-ran-text">{report.report_id}</h3>
          <p className="text-xs text-ran-muted mt-0.5">
            {report.period} · {vendor} · Generated {new Date(report.generated_at).toLocaleString()} by {report.generated_by}
          </p>
        </div>
        <button onClick={printReport}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-ran-border text-xs text-ran-muted hover:text-ran-accent hover:border-ran-accent/30 transition-colors">
          <Printer className="w-3.5 h-3.5" />Print / Save PDF
        </button>
      </div>

      {/* Alert stats */}
      <div>
        <p className="text-[10px] text-ran-muted uppercase tracking-wider mb-2">Alert Summary</p>
        <div className="flex gap-3 flex-wrap">
          {Object.entries(bySev).map(([s, c]) => (
            <div key={s} className={clsx("px-3 py-2 rounded-lg border",
              s === "critical" ? "bg-ran-danger/10 border-ran-danger/20" :
              s === "major"    ? "bg-ran-warning/10 border-ran-warning/20" :
              "bg-ran-accent/10 border-ran-accent/20")}>
              <p className="text-[10px] text-ran-muted capitalize">{s}</p>
              <p className="text-lg font-bold text-ran-text tabular-nums">{String(c)}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Top alert rules */}
      {report.alert_breakdown?.length > 0 && (
        <div>
          <p className="text-[10px] text-ran-muted uppercase tracking-wider mb-2">Top Alert Rules</p>
          <div className="space-y-1.5">
            {report.alert_breakdown.slice(0, 5).map((r: any) => (
              <div key={r.rule} className="flex items-center gap-3">
                <span className="text-xs text-ran-text flex-1">{r.rule}</span>
                <div className="w-24 h-1.5 rounded-full bg-ran-surface overflow-hidden">
                  <div className="h-full rounded-full bg-ran-accent" style={{ width: `${Math.min(100, (r.count / (report.alert_breakdown[0]?.count || 1)) * 100)}%` }} />
                </div>
                <span className="text-xs font-mono text-ran-muted w-8 text-right">{r.count}x</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Worst cells */}
      {report.worst_cells?.length > 0 && (
        <div>
          <p className="text-[10px] text-ran-muted uppercase tracking-wider mb-2">Worst 5 Cells (SINR)</p>
          <div className="space-y-1">
            {report.worst_cells.map((c: any, i: number) => (
              <div key={c.cell_id} className="flex items-center gap-3 text-xs">
                <span className="text-ran-muted w-4">{i + 1}.</span>
                <span className="font-mono text-ran-text flex-1">{c.cell_id}</span>
                <span className="text-ran-muted">{c.vendor}</span>
                <span className={clsx("font-mono tabular-nums", (c.avg_value ?? 0) < 0 ? "text-ran-danger" : "text-ran-warning")}>
                  {c.avg_value?.toFixed(1) ?? "—"} dB
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function ReportsSubTab() {
  const [period,  setPeriod]  = useState("daily");
  const [vendor,  setVendor]  = useState("all");
  const [report,  setReport]  = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error,   setError]   = useState("");

  async function handleGenerate() {
    setLoading(true);
    setError("");
    try {
      const r = await generateReport({ period, vendor: vendor === "all" ? undefined : vendor });
      setReport(r);
    } catch (e: any) {
      setError(e?.response?.data?.detail || "Failed to generate report");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-sm font-semibold text-ran-text">KPI Summary Reports</h2>
        <p className="text-xs text-ran-muted mt-0.5">
          Generate a snapshot report of current network health. Use Print → Save as PDF in the report view.
        </p>
      </div>

      {/* Config */}
      <div className="bg-ran-card border border-ran-border rounded-xl p-4 flex items-end gap-3 flex-wrap">
        <div>
          <p className="text-[10px] text-ran-muted uppercase tracking-wider mb-1.5">Period</p>
          <select value={period} onChange={(e) => setPeriod(e.target.value)}
            className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent/50">
            <option value="daily">Daily (last 24h)</option>
            <option value="weekly">Weekly (last 7d)</option>
          </select>
        </div>
        <div>
          <p className="text-[10px] text-ran-muted uppercase tracking-wider mb-1.5">Vendor</p>
          <select value={vendor} onChange={(e) => setVendor(e.target.value)}
            className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2 text-xs text-ran-text focus:outline-none focus:border-ran-accent/50">
            <option value="all">All vendors</option>
            <option value="ericsson">Ericsson</option>
            <option value="nokia">Nokia</option>
            <option value="huawei">Huawei</option>
          </select>
        </div>
        <button onClick={handleGenerate} disabled={loading}
          className="flex items-center gap-2 px-4 py-2 rounded-lg bg-ran-accent text-white text-sm font-medium hover:bg-ran-accent/90 transition-colors disabled:opacity-50">
          {loading ? <><RefreshCw className="w-4 h-4 animate-spin" />Generating…</> : <><FileBarChart2 className="w-4 h-4" />Generate Report</>}
        </button>
      </div>

      {error && <p className="text-xs text-ran-danger">{error}</p>}

      {report && <ReportView report={report} />}
    </div>
  );
}

// ── Main Component ────────────────────────────────────────────────────────────

export default function AdminTab() {
  const [tab, setTab] = useState<SubTab>("users");
  const user = useAuthStore((s) => s.user) as any;
  const isAdmin = user?.role === "admin";

  if (!isAdmin) {
    return (
      <div className="flex flex-col items-center justify-center h-full py-32 gap-4 text-ran-muted">
        <Shield className="w-12 h-12 opacity-30" />
        <p className="text-sm">Admin access required.</p>
        <p className="text-xs">Log in with an admin account to manage users and system settings.</p>
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6 fade-in">
      <div>
        <h1 className="text-xl font-bold text-ran-text flex items-center gap-2">
          <Shield className="w-5 h-5 text-ran-accent" />
          Administration
        </h1>
        <p className="text-ran-muted text-sm mt-0.5">Manage users, audit trail, data retention, and system settings</p>
      </div>

      {/* Sub-tab nav */}
      <div className="flex gap-1 bg-ran-surface border border-ran-border rounded-xl p-1 w-fit flex-wrap">
        {SUB_TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} onClick={() => setTab(id)}
            className={clsx("flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-all",
              tab === id ? "bg-ran-card text-ran-text shadow-sm" : "text-ran-muted hover:text-ran-text")}>
            <Icon className="w-3.5 h-3.5" />{label}
          </button>
        ))}
      </div>

      {tab === "users"     && <UsersSubTab />}
      {tab === "audit"     && <AuditSubTab />}
      {tab === "retention" && <RetentionSubTab />}
      {tab === "apidocs"   && <ApiDocsSubTab />}
      {tab === "reports"   && <ReportsSubTab />}
    </div>
  );
}
