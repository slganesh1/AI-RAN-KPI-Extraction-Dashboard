import React, { useState, useRef, useCallback, useEffect } from "react";
import {
  Upload, FileText, CheckCircle, AlertCircle, Loader2,
  Radio, Play, Square, X, Plus, Database, Sparkles,
} from "lucide-react";
import { uploadFileWithProgress, apiClient, seedDemoData } from "../../api/client";
import { useAuthStore } from "../../store/auth";
import clsx from "clsx";

type Vendor = "ericsson" | "nokia" | "huawei";

interface FileEntry {
  id:       string;
  file:     File;
  status:   "queued" | "uploading" | "success" | "error";
  progress: number;
  result:   any;
  error:    string;
}

const VENDOR_CONFIG: Record<Vendor, { color: string; accept: string; hint: string; dot: string }> = {
  ericsson: { color: "#0ea5e9", accept: ".xml,.csv", hint: "A*.xml (3GPP PM) or CSV", dot: "bg-sky-400" },
  nokia:    { color: "#10b981", accept: ".csv",      hint: "nokia_netact_*.csv",       dot: "bg-emerald-400" },
  huawei:   { color: "#f59e0b", accept: ".csv",      hint: "huawei_u2000_*.csv",       dot: "bg-amber-400" },
};

function uid() { return Math.random().toString(36).slice(2, 9); }
function fmt(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1_048_576) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1_048_576).toFixed(1)} MB`;
}

function VendorUploadCard({ vendor }: { vendor: Vendor }) {
  const [files,    setFiles]    = useState<FileEntry[]>([]);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const cfg = VENDOR_CONFIG[vendor];
  const { token } = useAuthStore();

  function addFiles(incoming: FileList | null) {
    if (!incoming) return;
    const entries: FileEntry[] = Array.from(incoming).map((f) => ({
      id: uid(), file: f, status: "queued", progress: 0, result: null, error: "",
    }));
    setFiles((prev) => [...prev, ...entries]);
  }

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    addFiles(e.dataTransfer.files);
  }, []);

  function removeFile(id: string) {
    setFiles((prev) => prev.filter((f) => f.id !== id));
  }

  async function handleUploadAll() {
    const queued = files.filter((f) => f.status === "queued");
    if (queued.length === 0) return;
    setUploading(true);

    for (const entry of queued) {
      setFiles((prev) => prev.map((f) => f.id === entry.id ? { ...f, status: "uploading", progress: 0 } : f));
      try {
        const result = await uploadFileWithProgress(
          entry.file,
          vendor,
          token || "",
          (pct) => setFiles((prev) => prev.map((f) => f.id === entry.id ? { ...f, progress: pct } : f)),
        );
        setFiles((prev) => prev.map((f) => f.id === entry.id ? { ...f, status: "success", progress: 100, result } : f));
      } catch (err: any) {
        setFiles((prev) => prev.map((f) => f.id === entry.id ? { ...f, status: "error", error: err?.message || "Upload failed" } : f));
      }
    }
    setUploading(false);
  }

  const queued  = files.filter((f) => f.status === "queued").length;
  const done    = files.filter((f) => f.status === "success").length;
  const errored = files.filter((f) => f.status === "error").length;

  return (
    <div className="bg-ran-card border border-ran-border rounded-xl p-5 flex flex-col gap-4">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className={clsx("w-2.5 h-2.5 rounded-full", cfg.dot)} />
          <h3 className="text-sm font-semibold text-ran-text capitalize">{vendor}</h3>
          <span className="text-[10px] text-ran-muted">{cfg.hint}</span>
        </div>
        {files.length > 0 && (
          <span className="text-[11px] text-ran-muted">
            {done}/{files.length} done{errored > 0 ? ` · ${errored} failed` : ""}
          </span>
        )}
      </div>

      {/* Drop zone */}
      <div
        onDrop={handleDrop}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onClick={() => inputRef.current?.click()}
        className={clsx(
          "border-2 border-dashed rounded-lg p-5 text-center cursor-pointer transition-colors",
          dragging
            ? "border-ran-accent bg-ran-accent/10"
            : "border-ran-border hover:border-ran-accent/40 hover:bg-ran-surface"
        )}
      >
        <input
          ref={inputRef}
          type="file"
          accept={cfg.accept}
          multiple
          className="hidden"
          onChange={(e) => addFiles(e.target.files)}
        />
        <Plus className="w-6 h-6 mx-auto mb-1.5 text-ran-muted" />
        <p className="text-xs text-ran-muted">Drop files here or click to browse</p>
        <p className="text-[10px] text-ran-muted/60 mt-0.5">Multiple files supported</p>
      </div>

      {/* File list */}
      {files.length > 0 && (
        <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
          {files.map((entry) => (
            <div key={entry.id} className={clsx(
              "rounded-lg border px-3 py-2 text-xs",
              entry.status === "success" ? "border-ran-success/20 bg-ran-success/5" :
              entry.status === "error"   ? "border-ran-danger/20 bg-ran-danger/5" :
              "border-ran-border bg-ran-surface"
            )}>
              <div className="flex items-center gap-2">
                <FileText className={clsx("w-3.5 h-3.5 flex-shrink-0",
                  entry.status === "success" ? "text-ran-success" :
                  entry.status === "error"   ? "text-ran-danger" :
                  "text-ran-muted"
                )} />
                <span className="flex-1 font-mono truncate text-ran-text">{entry.file.name}</span>
                <span className="text-ran-muted flex-shrink-0">{fmt(entry.file.size)}</span>
                {entry.status === "queued" && (
                  <button onClick={(e) => { e.stopPropagation(); removeFile(entry.id); }}
                    className="text-ran-muted hover:text-ran-danger transition-colors">
                    <X className="w-3 h-3" />
                  </button>
                )}
                {entry.status === "uploading" && <Loader2 className="w-3 h-3 text-ran-accent animate-spin flex-shrink-0" />}
                {entry.status === "success"   && <CheckCircle className="w-3 h-3 text-ran-success flex-shrink-0" />}
                {entry.status === "error"     && <AlertCircle className="w-3 h-3 text-ran-danger flex-shrink-0" />}
              </div>

              {/* Progress bar */}
              {entry.status === "uploading" && (
                <div className="mt-1.5 w-full h-1.5 rounded-full bg-ran-border overflow-hidden">
                  <div
                    className="h-full rounded-full bg-ran-accent transition-all duration-300"
                    style={{ width: `${entry.progress}%` }}
                  />
                </div>
              )}
              {entry.status === "uploading" && (
                <p className="text-ran-muted mt-0.5">{entry.progress}% uploaded</p>
              )}

              {/* Result */}
              {entry.status === "success" && entry.result && (
                <div className="mt-1.5 flex gap-3 text-[10px] text-ran-muted">
                  <span><span className="text-ran-success font-bold">{entry.result.records_processed ?? "—"}</span> records</span>
                  <span><span className="text-ran-success font-bold">{entry.result.points_written ?? "—"}</span> points</span>
                  <span><span className="text-ran-success font-bold">{entry.result.alerts_generated ?? "—"}</span> alerts</span>
                </div>
              )}

              {/* Error */}
              {entry.status === "error" && (
                <p className="mt-1 text-ran-danger">{entry.error}</p>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Upload button */}
      <button
        onClick={handleUploadAll}
        disabled={queued === 0 || uploading}
        className="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium transition-colors bg-ran-accent hover:bg-ran-accent/90 disabled:opacity-40 disabled:cursor-not-allowed text-white"
      >
        {uploading ? (
          <><Loader2 className="w-4 h-4 animate-spin" /> Uploading…</>
        ) : (
          <><Upload className="w-4 h-4" /> Upload {queued > 0 ? `${queued} file${queued !== 1 ? "s" : ""}` : ""}</>
        )}
      </button>
    </div>
  );
}

function LiveTrafficAgent() {
  const [running,    setRunning]    = useState(false);
  const [nextRun,    setNextRun]    = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<any>(null);
  const [busy,       setBusy]       = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const fetchStatus = useCallback(async () => {
    try {
      const { data } = await apiClient.get("/api/v1/ingest/live-agent/status");
      const d = data as any;
      setRunning(d?.running ?? false);
      setNextRun(d?.next_run ?? null);
      if (d?.last_result) setLastResult(d.last_result);
    } catch { /* ignore */ }
  }, []);

  useEffect(() => {
    fetchStatus();
    pollRef.current = setInterval(fetchStatus, 10_000);
    return () => { if (pollRef.current) clearInterval(pollRef.current); };
  }, [fetchStatus]);

  const start = async () => {
    setBusy(true);
    try { await apiClient.post("/api/v1/ingest/live-agent/start"); await fetchStatus(); }
    finally { setBusy(false); }
  };

  const stop = async () => {
    setBusy(true);
    try { await apiClient.post("/api/v1/ingest/live-agent/stop"); await fetchStatus(); }
    finally { setBusy(false); }
  };

  return (
    <div className="bg-ran-card border border-ran-border rounded-xl p-5">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Radio className={clsx("w-4 h-4", running ? "text-ran-success" : "text-ran-muted")} />
          <h3 className="text-sm font-semibold text-ran-text">Live Traffic Agent</h3>
          {running && (
            <span className="flex items-center gap-1 text-[10px] text-ran-success">
              <span className="w-1.5 h-1.5 rounded-full bg-ran-success animate-pulse" />active
            </span>
          )}
        </div>
        <button onClick={running ? stop : start} disabled={busy}
          className={clsx("flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-medium transition-colors disabled:opacity-50",
            running
              ? "bg-ran-danger/20 text-ran-danger hover:bg-ran-danger/30 border border-ran-danger/30"
              : "bg-ran-success/20 text-ran-success hover:bg-ran-success/30 border border-ran-success/30"
          )}>
          {running ? <><Square className="w-3 h-3" /> Stop</> : <><Play className="w-3 h-3" /> Start</>}
        </button>
      </div>

      <p className="text-xs text-ran-muted mb-3">
        Runs on the <strong className="text-ran-text">server</strong> — generates synthetic live KPI data for all three vendors every 60 seconds and ingests it directly into InfluxDB.
      </p>

      <div className="grid grid-cols-3 gap-3 mb-3">
        {[
          { label: "Status",      value: running ? "Running" : "Stopped", color: running ? "text-ran-success" : "text-ran-muted" },
          { label: "Last Points", value: lastResult?.points_written ?? "—" },
          { label: "Last Alerts", value: lastResult?.alerts_generated ?? "—" },
        ].map(({ label, value, color }) => (
          <div key={label} className="bg-ran-surface rounded-lg p-3 text-center">
            <p className="text-[10px] text-ran-muted uppercase tracking-wider mb-1">{label}</p>
            <p className={clsx("text-xs font-bold", color ?? "text-ran-text")}>{String(value)}</p>
          </div>
        ))}
      </div>

      {lastResult?.ran_at && (
        <p className="text-[10px] text-ran-muted font-mono">
          Last run: {new Date(lastResult.ran_at).toLocaleTimeString()}
          {nextRun && <> · Next: {new Date(nextRun).toLocaleTimeString()}</>}
        </p>
      )}
    </div>
  );
}

// ── Demo seed (Item 33) ───────────────────────────────────────────────────────

function DemoSeedCard() {
  const [days, setDays] = useState(7);
  const [status, setStatus] = useState<"idle" | "confirming" | "running" | "done" | "error">("idle");
  const [result, setResult] = useState<any>(null);
  const [error, setError]   = useState("");

  async function handleSeed() {
    setStatus("running");
    setError("");
    setResult(null);
    try {
      const res = await seedDemoData(days);
      setResult(res);
      setStatus("done");
    } catch (e: any) {
      setError(e?.response?.data?.detail || e?.message || "Seed failed");
      setStatus("error");
    }
  }

  return (
    <div className="bg-ran-card border border-ran-border rounded-xl p-5">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-ran-accent" />
          <h3 className="text-sm font-semibold text-ran-text">Demo Data Seed</h3>
        </div>
        {status === "done" && <CheckCircle className="w-4 h-4 text-ran-success" />}
        {status === "error" && <AlertCircle className="w-4 h-4 text-ran-danger" />}
      </div>

      <p className="text-xs text-ran-muted mb-4">
        Injects <strong className="text-ran-text">realistic historical KPI data</strong> for all 15 cells
        (Ericsson · Nokia · Huawei) at 15-minute intervals. Populates charts, SLA reports, and
        anomaly detection from day one — no live traffic agent required.
      </p>

      {/* Stats preview */}
      <div className="grid grid-cols-3 gap-3 mb-4">
        {[
          { label: "Cells",        value: "15" },
          { label: "Interval",     value: "15 min" },
          { label: "~Points",      value: `${(15 * days * 24 * 4 * 12).toLocaleString()}` },
        ].map(({ label, value }) => (
          <div key={label} className="bg-ran-surface rounded-lg p-2.5 text-center">
            <p className="text-[10px] text-ran-muted uppercase tracking-wider">{label}</p>
            <p className="text-xs font-bold text-ran-text mt-0.5">{value}</p>
          </div>
        ))}
      </div>

      {/* Day selector */}
      <div className="flex items-center gap-3 mb-4">
        <span className="text-xs text-ran-muted">Days of history:</span>
        <div className="flex gap-1.5">
          {[1, 3, 7, 14].map((d) => (
            <button key={d} onClick={() => setDays(d)}
              className={clsx("px-2.5 py-1 rounded-lg text-xs font-medium transition-colors",
                days === d ? "bg-ran-accent text-white" : "border border-ran-border text-ran-muted hover:text-ran-text")}>
              {d}d
            </button>
          ))}
        </div>
      </div>

      {/* Confirm / Run */}
      {status === "idle" && (
        <button onClick={() => setStatus("confirming")}
          className="w-full flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg bg-ran-accent hover:bg-ran-accent/90 text-white text-sm font-medium transition-colors">
          <Database className="w-4 h-4" /> Seed {days} days of demo data
        </button>
      )}

      {status === "confirming" && (
        <div className="space-y-3">
          <p className="text-xs text-amber-400 font-medium">
            This will write ~{(15 * days * 24 * 4 * 12).toLocaleString()} InfluxDB points. Existing data is NOT overwritten (InfluxDB deduplicates by timestamp + tags). Continue?
          </p>
          <div className="flex gap-2">
            <button onClick={handleSeed}
              className="flex-1 flex items-center justify-center gap-2 px-4 py-2 rounded-lg bg-ran-accent text-white text-xs font-medium hover:bg-ran-accent/90 transition-colors">
              <CheckCircle className="w-3.5 h-3.5" /> Yes, seed data
            </button>
            <button onClick={() => setStatus("idle")}
              className="px-4 py-2 rounded-lg border border-ran-border text-ran-muted text-xs hover:text-ran-text transition-colors">
              Cancel
            </button>
          </div>
        </div>
      )}

      {status === "running" && (
        <div className="flex items-center justify-center gap-3 py-3">
          <Loader2 className="w-5 h-5 animate-spin text-ran-accent" />
          <div>
            <p className="text-xs font-medium text-ran-text">Seeding {days} days…</p>
            <p className="text-[10px] text-ran-muted">Writing to InfluxDB in batches — this may take 15–60 seconds</p>
          </div>
        </div>
      )}

      {status === "done" && result && (
        <div className="space-y-3">
          <div className="grid grid-cols-3 gap-3">
            {[
              { label: "Points Written", value: result.points_written?.toLocaleString() ?? "—" },
              { label: "Time Steps",     value: result.time_steps ?? "—" },
              { label: "Elapsed",        value: `${result.elapsed_seconds}s` },
            ].map(({ label, value }) => (
              <div key={label} className="bg-ran-surface rounded-lg p-2.5 text-center">
                <p className="text-[10px] text-ran-muted uppercase tracking-wider">{label}</p>
                <p className="text-xs font-bold text-ran-success mt-0.5">{value}</p>
              </div>
            ))}
          </div>
          <button onClick={() => setStatus("idle")}
            className="w-full py-2 rounded-lg border border-ran-border text-ran-muted text-xs hover:text-ran-text transition-colors">
            Seed again
          </button>
        </div>
      )}

      {status === "error" && (
        <div className="space-y-2">
          <p className="text-xs text-ran-danger">{error}</p>
          <button onClick={() => setStatus("idle")}
            className="w-full py-2 rounded-lg border border-ran-border text-ran-muted text-xs hover:text-ran-text transition-colors">
            Try again
          </button>
        </div>
      )}
    </div>
  );
}

export default function UploadTab() {
  return (
    <div className="p-6 space-y-6 fade-in">
      <div>
        <h1 className="text-xl font-bold text-ran-text flex items-center gap-2">
          <Upload className="w-5 h-5 text-ran-accent" />
          Data Ingestion
        </h1>
        <p className="text-ran-muted text-sm mt-0.5">Upload vendor PM exports (multiple files supported) or run the live traffic agent</p>
      </div>

      <div>
        <h2 className="text-sm font-semibold text-ran-text mb-3">Upload PM Export Files</h2>
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          {(["ericsson", "nokia", "huawei"] as Vendor[]).map((v) => (
            <VendorUploadCard key={v} vendor={v} />
          ))}
        </div>
      </div>

      <div>
        <h2 className="text-sm font-semibold text-ran-text mb-3">Live Traffic Simulation</h2>
        <LiveTrafficAgent />
      </div>

      <div>
        <h2 className="text-sm font-semibold text-ran-text mb-3">Demo Data Seed</h2>
        <DemoSeedCard />
      </div>
    </div>
  );
}
