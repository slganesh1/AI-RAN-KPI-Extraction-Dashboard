import React, { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Folder, Radio, Rss, Play, Square, RefreshCw, CheckCircle2,
  XCircle, Send, Wifi, Cpu, Clock, Activity, FlaskConical, ExternalLink,
  Zap,
} from "lucide-react";
import {
  getAllSourcesStatus,
  startFolderWatcher, stopFolderWatcher,
  startSNMP, stopSNMP, sendSNMPTestTrap,
  startKafkaConsumer, stopKafkaConsumer,
  startKafkaProducer, stopKafkaProducer, sendKafkaMessage,
  startUERANSIM, stopUERANSIM,
  startSimulator, stopSimulator,
  getTrainingStatus, triggerTraining, getMlflowRuns,
} from "../../api/client";
import clsx from "clsx";

function StatusDot({ running }: { running: boolean }) {
  return (
    <span className={clsx(
      "inline-block w-2 h-2 rounded-full mr-2",
      running ? "bg-ran-success animate-pulse" : "bg-ran-muted",
    )} />
  );
}

function StatRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between py-1.5 border-b border-ran-border/40 last:border-0">
      <span className="text-xs text-ran-muted">{label}</span>
      <span className="text-xs text-ran-text font-mono">{value ?? "—"}</span>
    </div>
  );
}

// ── Folder Watcher Card ────────────────────────────────────────────────────────
function FolderWatcherCard({ status, onStart, onStop, isPending }: {
  status: any;
  onStart: () => void;
  onStop: () => void;
  isPending: boolean;
}) {
  const running = status?.running ?? false;
  return (
    <div className="bg-ran-card border border-ran-border rounded-xl p-5 space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Folder className="w-5 h-5 text-ran-accent" />
          <div>
            <h3 className="text-sm font-semibold text-ran-text">PM File Folder Watcher</h3>
            <p className="text-[11px] text-ran-muted">Option A · Watches vendor drop directories for new PM exports</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <StatusDot running={running} />
          <span className="text-xs text-ran-muted">{running ? "Running" : "Stopped"}</span>
        </div>
      </div>

      <div className="text-xs text-ran-muted bg-ran-surface rounded-lg p-3 font-mono space-y-0.5">
        <p>Ericsson → /app/data/watch/ericsson/*.xml</p>
        <p>Nokia    → /app/data/watch/nokia/*.csv</p>
        <p>Huawei   → /app/data/watch/huawei/*.csv</p>
      </div>

      <div className="space-y-0.5">
        <StatRow label="Files processed" value={status?.files_processed ?? 0} />
        <StatRow label="Errors" value={status?.errors ?? 0} />
        <StatRow label="Last file" value={status?.last_file ?? "none"} />
        <StatRow label="Started at" value={status?.started_at ? new Date(status.started_at).toLocaleTimeString() : "—"} />
      </div>

      <div className="flex gap-2">
        <button
          onClick={onStart}
          disabled={running || isPending}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-ran-success/20 border border-ran-success/30 text-ran-success hover:bg-ran-success/30 disabled:opacity-40 transition-colors"
        >
          <Play className="w-3.5 h-3.5" /> Start
        </button>
        <button
          onClick={onStop}
          disabled={!running || isPending}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-ran-danger/10 border border-ran-danger/30 text-ran-danger hover:bg-ran-danger/20 disabled:opacity-40 transition-colors"
        >
          <Square className="w-3.5 h-3.5" /> Stop
        </button>
      </div>

      <div className="text-[11px] text-ran-muted bg-ran-surface rounded-lg p-3">
        <p className="font-semibold text-ran-text mb-1">How to use:</p>
        <p>Drop PM files into the watch directories on the host machine — they are automatically ingested every 15 seconds. Processed files are moved to a <code className="text-ran-accent">processed/</code> subfolder.</p>
      </div>
    </div>
  );
}

// ── SNMP Card ─────────────────────────────────────────────────────────────────
function SNMPCard({ status, onStart, onStop, isPending }: {
  status: any;
  onStart: () => void;
  onStop: () => void;
  isPending: boolean;
}) {
  const running = status?.running ?? false;
  const [vendor, setVendor] = useState("ericsson");
  const [cellId, setCellId] = useState("CELL_001");
  const [testResult, setTestResult] = useState<string | null>(null);
  const qc = useQueryClient();

  const sendTrap = async () => {
    try {
      const kpis = {
        rsrp_dbm: -88.5 + Math.random() * 10 - 5,
        sinr_db: 8.0 + Math.random() * 4 - 2,
        prb_utilization_pct: 50 + Math.random() * 30,
        drop_call_rate_pct: Math.random() * 0.5,
        cssr_pct: 98 + Math.random() * 2,
      };
      await sendSNMPTestTrap(vendor, cellId, kpis);
      setTestResult(`Trap injected → ${vendor}/${cellId} (${Object.keys(kpis).length} KPIs)`);
      qc.invalidateQueries({ queryKey: ["sources-status"] });
    } catch (e: any) {
      setTestResult(`Error: ${e?.response?.data?.detail || e.message}`);
    }
  };

  return (
    <div className="bg-ran-card border border-ran-border rounded-xl p-5 space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Radio className="w-5 h-5 text-ran-warning" />
          <div>
            <h3 className="text-sm font-semibold text-ran-text">SNMP Trap Receiver</h3>
            <p className="text-[11px] text-ran-muted">Option B · Listens for PM threshold traps from RAN elements</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <StatusDot running={running} />
          <span className="text-xs text-ran-muted">{running ? `Listening :${status?.port ?? 1620}` : "Stopped"}</span>
        </div>
      </div>

      <div className="space-y-0.5">
        <StatRow label="UDP port" value={status?.port ?? 1620} />
        <StatRow label="Traps received" value={status?.traps_received ?? 0} />
        <StatRow label="Records ingested" value={status?.records_ingested ?? 0} />
        <StatRow label="Errors" value={status?.errors ?? 0} />
        <StatRow label="Last trap from" value={status?.last_trap_from ?? "none"} />
      </div>

      <div className="flex gap-2">
        <button
          onClick={onStart}
          disabled={running || isPending}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-ran-success/20 border border-ran-success/30 text-ran-success hover:bg-ran-success/30 disabled:opacity-40 transition-colors"
        >
          <Play className="w-3.5 h-3.5" /> Start
        </button>
        <button
          onClick={onStop}
          disabled={!running || isPending}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-ran-danger/10 border border-ran-danger/30 text-ran-danger hover:bg-ran-danger/20 disabled:opacity-40 transition-colors"
        >
          <Square className="w-3.5 h-3.5" /> Stop
        </button>
      </div>

      {/* Test trap injector */}
      <div className="border border-ran-border rounded-lg p-3 space-y-2">
        <p className="text-[11px] font-semibold text-ran-text">Inject Test Trap</p>
        <div className="flex gap-2">
          <select
            value={vendor}
            onChange={(e) => setVendor(e.target.value)}
            className="flex-1 px-2 py-1.5 text-xs bg-ran-surface border border-ran-border rounded-lg text-ran-text"
          >
            {["ericsson", "nokia", "huawei"].map((v) => (
              <option key={v} value={v}>{v}</option>
            ))}
          </select>
          <input
            value={cellId}
            onChange={(e) => setCellId(e.target.value)}
            placeholder="CELL_001"
            className="flex-1 px-2 py-1.5 text-xs bg-ran-surface border border-ran-border rounded-lg text-ran-text placeholder:text-ran-muted"
          />
          <button
            onClick={sendTrap}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs bg-ran-accent/20 border border-ran-accent/30 text-ran-accent hover:bg-ran-accent/30 transition-colors"
          >
            <Send className="w-3 h-3" /> Send
          </button>
        </div>
        {testResult && (
          <p className="text-[11px] text-ran-success font-mono">{testResult}</p>
        )}
      </div>

      <div className="text-[11px] text-ran-muted bg-ran-surface rounded-lg p-3">
        <p className="font-semibold text-ran-text mb-1">Real network setup:</p>
        <p>Configure ENM/NetAct/U2000 to forward traps to <code className="text-ran-accent">{"<host-ip>:1620"}</code> (UDP). Use the "Inject Test Trap" button to verify ingestion without real network equipment.</p>
      </div>
    </div>
  );
}

// ── Kafka Card ────────────────────────────────────────────────────────────────
function KafkaCard({ status, onConsumerStart, onConsumerStop, onProducerStart, onProducerStop, isPending }: {
  status: any;
  onConsumerStart: () => void;
  onConsumerStop: () => void;
  onProducerStart: () => void;
  onProducerStop: () => void;
  isPending: boolean;
}) {
  const consumer = status?.kafka_consumer;
  const producer = status?.kafka_producer;
  const consumerRunning = consumer?.running ?? false;
  const producerRunning = producer?.running ?? false;
  const [testResult, setTestResult] = useState<string | null>(null);

  const sendTest = async () => {
    try {
      await sendKafkaMessage("CELL_001", "ericsson");
      setTestResult("Message sent to ran.kpi.raw topic");
    } catch (e: any) {
      setTestResult(`Error: ${e?.response?.data?.detail || e.message}`);
    }
  };

  return (
    <div className="bg-ran-card border border-ran-border rounded-xl p-5 space-y-4">
      <div className="flex items-center gap-2">
        <Rss className="w-5 h-5 text-ran-success" />
        <div>
          <h3 className="text-sm font-semibold text-ran-text">Kafka Stream (Option C)</h3>
          <p className="text-[11px] text-ran-muted">Real-time KPI ingestion via ran.kpi.raw topic</p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4">
        {/* Consumer */}
        <div className="border border-ran-border rounded-lg p-3 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-ran-text">Consumer</span>
            <div className="flex items-center gap-1">
              <StatusDot running={consumerRunning} />
              <span className="text-[11px] text-ran-muted">{consumerRunning ? "On" : "Off"}</span>
            </div>
          </div>
          <StatRow label="Messages" value={consumer?.messages_processed ?? 0} />
          <StatRow label="Errors" value={consumer?.errors ?? 0} />
          <div className="flex gap-1.5 pt-1">
            <button onClick={onConsumerStart} disabled={consumerRunning || isPending}
              className="flex-1 flex items-center justify-center gap-1 py-1 rounded text-[11px] bg-ran-success/20 border border-ran-success/30 text-ran-success hover:bg-ran-success/30 disabled:opacity-40 transition-colors">
              <Play className="w-3 h-3" /> Start
            </button>
            <button onClick={onConsumerStop} disabled={!consumerRunning || isPending}
              className="flex-1 flex items-center justify-center gap-1 py-1 rounded text-[11px] bg-ran-danger/10 border border-ran-danger/30 text-ran-danger hover:bg-ran-danger/20 disabled:opacity-40 transition-colors">
              <Square className="w-3 h-3" /> Stop
            </button>
          </div>
        </div>

        {/* Test Producer */}
        <div className="border border-ran-border rounded-lg p-3 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-ran-text">Test Producer</span>
            <div className="flex items-center gap-1">
              <StatusDot running={producerRunning} />
              <span className="text-[11px] text-ran-muted">{producerRunning ? `On (${producer?.interval_seconds}s)` : "Off"}</span>
            </div>
          </div>
          <StatRow label="Sent" value={producer?.messages_sent ?? 0} />
          <StatRow label="Errors" value={producer?.errors ?? 0} />
          <div className="flex gap-1.5 pt-1">
            <button onClick={onProducerStart} disabled={producerRunning || isPending}
              className="flex-1 flex items-center justify-center gap-1 py-1 rounded text-[11px] bg-ran-success/20 border border-ran-success/30 text-ran-success hover:bg-ran-success/30 disabled:opacity-40 transition-colors">
              <Play className="w-3 h-3" /> Start
            </button>
            <button onClick={onProducerStop} disabled={!producerRunning || isPending}
              className="flex-1 flex items-center justify-center gap-1 py-1 rounded text-[11px] bg-ran-danger/10 border border-ran-danger/30 text-ran-danger hover:bg-ran-danger/20 disabled:opacity-40 transition-colors">
              <Square className="w-3 h-3" /> Stop
            </button>
          </div>
        </div>
      </div>

      <div className="border border-ran-border rounded-lg p-3 space-y-2">
        <p className="text-[11px] font-semibold text-ran-text">Send Single Test Message</p>
        <div className="flex gap-2">
          <button
            onClick={sendTest}
            className="flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs bg-ran-success/20 border border-ran-success/30 text-ran-success hover:bg-ran-success/30 transition-colors"
          >
            <Send className="w-3 h-3" /> Send CELL_001 / ericsson
          </button>
        </div>
        {testResult && <p className="text-[11px] text-ran-success font-mono">{testResult}</p>}
      </div>

      <div className="text-[11px] text-ran-muted bg-ran-surface rounded-lg p-3">
        <p className="font-semibold text-ran-text mb-1">Message format (ran.kpi.raw):</p>
        <pre className="text-ran-accent overflow-x-auto">{`{"cell_id":"CELL_001","vendor":"ericsson",
 "timestamp":"2024-01-15T10:00:00Z",
 "kpis":{"rsrp_dbm":-88.5,"sinr_db":9.2,...}}`}</pre>
      </div>
    </div>
  );
}

// ── Live KPI Simulator Card ───────────────────────────────────────────────────
function SimulatorCard({ status, onStart, onStop, isPending }: {
  status: any;
  onStart: () => void;
  onStop: () => void;
  isPending: boolean;
}) {
  const running = status?.running ?? false;
  return (
    <div className={clsx(
      "bg-ran-card border rounded-xl p-5 space-y-4",
      running ? "border-ran-success/40" : "border-ran-border",
    )}>
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Zap className={clsx("w-5 h-5", running ? "text-ran-success" : "text-ran-accent")} />
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-sm font-semibold text-ran-text">Live KPI Simulator</h3>
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-ran-success/10 border border-ran-success/30 text-ran-success font-medium uppercase">
                Recommended
              </span>
            </div>
            <p className="text-[11px] text-ran-muted">Option F · Built-in simulator — no external infra needed</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className={clsx(
            "flex items-center text-xs font-medium px-2 py-1 rounded-lg border",
            running
              ? "text-ran-success bg-ran-success/10 border-ran-success/30"
              : "text-ran-muted bg-ran-surface border-ran-border",
          )}>
            <StatusDot running={running} />
            {running ? "Running" : "Stopped"}
          </span>
          {running ? (
            <button
              onClick={onStop}
              disabled={isPending}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-ran-danger/10 border border-ran-danger/30
                         text-ran-danger text-xs font-medium hover:bg-ran-danger/20 transition-colors disabled:opacity-50"
            >
              <Square className="w-3.5 h-3.5" /> Stop
            </button>
          ) : (
            <button
              onClick={onStart}
              disabled={isPending}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-ran-success/10 border border-ran-success/30
                         text-ran-success text-xs font-medium hover:bg-ran-success/20 transition-colors disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" /> Start
            </button>
          )}
        </div>
      </div>

      <div className="space-y-1">
        <StatRow label="Cells simulated" value={status?.cells ?? 15} />
        <StatRow label="Records written to InfluxDB" value={status?.records_written ?? 0} />
        <StatRow label="Alerts generated" value={status?.alerts_generated ?? 0} />
        <StatRow label="Errors" value={status?.errors ?? 0} />
        <StatRow label="Interval" value={status?.interval_seconds ? `${status.interval_seconds}s` : "30s"} />
        <StatRow label="Last tick" value={status?.last_tick ? new Date(status.last_tick).toLocaleTimeString() : "—"} />
      </div>

      {running && (
        <div className="rounded-lg bg-ran-success/5 border border-ran-success/20 p-3 text-xs text-ran-success">
          Generating KPI data for 15 cells (5 × Ericsson, Nokia, Huawei) every {status?.interval_seconds ?? 30}s.
          Data appears in Cells, RCA, Prediction, and Charts within one interval.
        </div>
      )}

      {!running && (
        <div className="rounded-lg bg-ran-accent/5 border border-ran-accent/20 p-3 text-xs text-ran-muted">
          <span className="text-ran-text font-medium">How to use:</span> Click Start to begin generating synthetic KPI data
          for 15 cells across 3 vendors. Data is written to InfluxDB every 30 seconds and will populate
          Cells, RCA, Prediction, and Dashboard charts automatically.
        </div>
      )}
    </div>
  );
}

// ── UERANSIM Card ─────────────────────────────────────────────────────────────
function UERANSIMCard({ status, onStart, onStop, isPending }: {
  status: any;
  onStart: () => void;
  onStop: () => void;
  isPending: boolean;
}) {
  const running = status?.running ?? false;
  const logExists = status?.log_dir_exists ?? false;

  return (
    <div className="bg-ran-card border border-ran-border rounded-xl p-5 space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Cpu className="w-5 h-5 text-ran-accent" />
          <div>
            <h3 className="text-sm font-semibold text-ran-text">UERANSIM Bridge</h3>
            <p className="text-[11px] text-ran-muted">5G NR log simulator · gNB + UE log parser → InfluxDB</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <StatusDot running={running} />
          <span className="text-xs text-ran-muted">{running ? "Running" : "Stopped"}</span>
        </div>
      </div>

      {/* Log dir health */}
      <div className={clsx(
        "flex items-center gap-2 px-3 py-2 rounded-lg text-xs border",
        logExists
          ? "bg-ran-success/10 border-ran-success/30 text-ran-success"
          : "bg-ran-warning/10 border-ran-warning/30 text-ran-warning",
      )}>
        {logExists ? <CheckCircle2 className="w-3.5 h-3.5" /> : <XCircle className="w-3.5 h-3.5" />}
        {logExists
          ? `Log directory found: ${status?.log_dir}`
          : "Log directory not found — start UERANSIM containers first (see setup below)"}
      </div>

      <div className="grid grid-cols-2 gap-3">
        <StatRow label="Cells tracked" value={(status?.cells_tracked || []).length} />
        <StatRow label="Events parsed" value={status?.events_parsed ?? 0} />
        <StatRow label="Points written" value={status?.records_written ?? 0} />
        <StatRow label="Errors" value={status?.errors ?? 0} />
        <StatRow label="Last flush" value={status?.last_flush ? new Date(status.last_flush).toLocaleTimeString() : "—"} />
        <StatRow label="Interval" value={`${status?.interval_seconds ?? 30}s`} />
      </div>

      {(status?.cells_tracked || []).length > 0 && (
        <div>
          <p className="text-[10px] uppercase tracking-wider text-ran-muted mb-1.5">Tracked Cells</p>
          <div className="flex flex-wrap gap-1.5">
            {status.cells_tracked.map((c: string) => (
              <span key={c} className="text-[11px] font-mono px-2 py-0.5 rounded bg-ran-surface border border-ran-border text-ran-text">{c}</span>
            ))}
          </div>
        </div>
      )}

      <div className="flex gap-2">
        <button onClick={onStart} disabled={running || isPending}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-ran-success/20 border border-ran-success/30 text-ran-success hover:bg-ran-success/30 disabled:opacity-40 transition-colors">
          <Play className="w-3.5 h-3.5" /> Start Bridge
        </button>
        <button onClick={onStop} disabled={!running || isPending}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-ran-danger/10 border border-ran-danger/30 text-ran-danger hover:bg-ran-danger/20 disabled:opacity-40 transition-colors">
          <Square className="w-3.5 h-3.5" /> Stop Bridge
        </button>
      </div>

      {/* Setup instructions */}
      <div className="text-[11px] text-ran-muted bg-ran-surface rounded-lg p-3 space-y-1.5">
        <p className="font-semibold text-ran-text">How it works:</p>
        <p>Click <strong className="text-ran-accent">Start Bridge</strong> to launch the built-in 5G NR log simulator + parser.</p>
        <p className="mt-1">The simulator generates UERANSIM-format <code className="text-ran-accent">gnb.log</code>, <code className="text-ran-accent">ue1.log</code>, <code className="text-ran-accent">ue2.log</code> files every 10 seconds, with 2 UEs registering and sending measurement reports (RSRP, SINR, DL throughput). The bridge parses those files and writes KPIs to InfluxDB every 30 seconds under vendor <code className="text-ran-accent">ueransim</code>.</p>
        <p className="pt-1 text-ran-text font-semibold">KPIs extracted:</p>
        <p>RSRP · SINR · DL Throughput · PRB Utilization · CSSR · HO Failure Rate · VoLTE MOS</p>
      </div>
    </div>
  );
}

// ── Live Data Scheduler Card ───────────────────────────────────────────────────
function LiveDataCard({ schedStatus }: { schedStatus: any }) {
  const live = schedStatus?.live_data;
  const running = schedStatus?.scheduler_running ?? false;
  const lastRun = live?.last_run;

  return (
    <div className="bg-ran-card border border-ran-border rounded-xl p-5 space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Activity className="w-5 h-5 text-ran-accent" />
          <div>
            <h3 className="text-sm font-semibold text-ran-text">Live KPI Simulator</h3>
            <p className="text-[11px] text-ran-muted">Auto-generates synthetic KPI data to keep dashboards live</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <StatusDot running={running} />
          <span className="text-xs text-ran-muted">{running ? "Active" : "Stopped"}</span>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-x-6">
        <StatRow label="Interval" value={`Every ${live?.interval_minutes ?? 5} min`} />
        <StatRow label="Next run" value={live?.next_run_utc ? new Date(live.next_run_utc).toLocaleTimeString() : "—"} />
        <StatRow label="Last points written" value={lastRun?.points_written ?? "—"} />
        <StatRow label="Last alerts generated" value={lastRun?.alerts_generated ?? "—"} />
        <StatRow label="Last run" value={lastRun?.ran_at ? new Date(lastRun.ran_at).toLocaleTimeString() : "Never"} />
        <StatRow label="Status" value={lastRun?.error ? "Error" : (lastRun ? "OK" : "Pending")} />
      </div>

      {lastRun?.error && (
        <div className="text-xs text-ran-danger bg-ran-danger/10 border border-ran-danger/20 rounded-lg px-3 py-2">
          {lastRun.error}
        </div>
      )}

      <div className="text-[11px] text-ran-muted bg-ran-surface rounded-lg p-3">
        <p className="font-semibold text-ran-text mb-1 flex items-center gap-1.5">
          <Clock className="w-3 h-3" /> Writes every 5 minutes
        </p>
        <p>3 vendors × 10 cells × 15 KPIs = <span className="text-ran-accent font-mono">450 points/cycle</span></p>
        <p className="mt-1">Correlation rules run on each cycle — alerts auto-generated when thresholds exceeded.</p>
      </div>
    </div>
  );
}


// ── MLflow Card ───────────────────────────────────────────────────────────────
function MLflowCard() {
  const qc = useQueryClient();
  const [triggerResult, setTriggerResult] = useState<string | null>(null);

  const { data: runsData, isFetching: runsFetching } = useQuery({
    queryKey: ["mlflow-runs"],
    queryFn: () => getMlflowRuns(8),
    refetchInterval: 60_000,
  });

  const trainMut = useMutation({
    mutationFn: triggerTraining,
    onSuccess: (res) => {
      setTriggerResult(res?.message ?? "Training triggered");
      setTimeout(() => qc.invalidateQueries({ queryKey: ["mlflow-runs"] }), 5000);
    },
    onError: (e: any) => {
      setTriggerResult(`Error: ${e?.response?.data?.detail || e.message}`);
    },
  });

  const runs: any[] = runsData?.runs ?? [];
  const mlflowUrl = runsData?.mlflow_url ?? "http://localhost:5001";

  const statusColor = (s: string) => {
    if (s === "FINISHED") return "text-ran-success";
    if (s === "RUNNING")  return "text-ran-accent animate-pulse";
    if (s === "FAILED")   return "text-ran-danger";
    return "text-ran-muted";
  };

  return (
    <div className="bg-ran-card border border-ran-border rounded-xl p-5 space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <FlaskConical className="w-5 h-5 text-ran-accent" />
          <div>
            <h3 className="text-sm font-semibold text-ran-text">MLflow Experiment Tracking</h3>
            <p className="text-[11px] text-ran-muted">Logs metrics + artifacts for every training run</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <a
            href={mlflowUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs bg-ran-surface border border-ran-border text-ran-muted hover:text-ran-accent transition-colors"
          >
            <ExternalLink className="w-3 h-3" /> MLflow UI
          </a>
          <button
            onClick={() => { setTriggerResult(null); trainMut.mutate(); }}
            disabled={trainMut.isPending}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-ran-accent/20 border border-ran-accent/30 text-ran-accent hover:bg-ran-accent/30 disabled:opacity-40 transition-colors"
          >
            <Play className="w-3.5 h-3.5" />
            {trainMut.isPending ? "Triggering…" : "Train Now"}
          </button>
        </div>
      </div>

      {triggerResult && (
        <div className="text-[11px] text-ran-success bg-ran-success/10 border border-ran-success/20 rounded-lg px-3 py-2">
          {triggerResult}
        </div>
      )}

      {runsData?.note && (
        <div className="text-[11px] text-ran-warning bg-ran-warning/10 border border-ran-warning/20 rounded-lg px-3 py-2">
          {runsData.note}
        </div>
      )}

      {runsData?.error && (
        <div className="text-[11px] text-ran-danger bg-ran-danger/10 border border-ran-danger/20 rounded-lg px-3 py-2">
          MLflow unreachable: {runsData.error}
        </div>
      )}

      {runs.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="w-full text-[11px]">
            <thead>
              <tr className="border-b border-ran-border text-ran-muted">
                <th className="text-left py-1.5 pr-3 font-medium">Run</th>
                <th className="text-left py-1.5 pr-3 font-medium">Status</th>
                <th className="text-left py-1.5 pr-3 font-medium">Started</th>
                <th className="text-right py-1.5 pr-3 font-medium">Samples</th>
                <th className="text-right py-1.5 pr-3 font-medium">Anomaly Rate</th>
                <th className="text-right py-1.5 font-medium">F1 (Classifier)</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.run_id} className="border-b border-ran-border/30 hover:bg-ran-surface/50 transition-colors">
                  <td className="py-1.5 pr-3 font-mono text-ran-accent">{r.run_name || r.run_id}</td>
                  <td className={clsx("py-1.5 pr-3 font-medium", statusColor(r.status))}>{r.status}</td>
                  <td className="py-1.5 pr-3 text-ran-muted">
                    {r.started_at ? new Date(r.started_at).toLocaleString() : "—"}
                    {r.duration_s != null && <span className="ml-1 text-ran-muted/60">({r.duration_s}s)</span>}
                  </td>
                  <td className="py-1.5 pr-3 text-right font-mono text-ran-text">{r.metrics?.anomaly_n_samples ?? "—"}</td>
                  <td className="py-1.5 pr-3 text-right font-mono">
                    <span className={clsx(
                      r.metrics?.anomaly_anomaly_rate > 0.2 ? "text-ran-danger" : "text-ran-success"
                    )}>
                      {r.metrics?.anomaly_anomaly_rate != null
                        ? `${(r.metrics.anomaly_anomaly_rate * 100).toFixed(1)}%`
                        : "—"}
                    </span>
                  </td>
                  <td className="py-1.5 text-right font-mono text-ran-text">
                    {r.metrics?.classifier_f1_weighted != null
                      ? r.metrics.classifier_f1_weighted.toFixed(3)
                      : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        !runsData?.error && !runsData?.note && (
          <div className="flex items-center justify-center h-16 text-ran-muted text-xs">
            {runsFetching ? "Loading runs…" : "No runs yet"}
          </div>
        )
      )}

      <div className="text-[11px] text-ran-muted bg-ran-surface rounded-lg p-3">
        <p className="font-semibold text-ran-text mb-1">Experiment: <span className="text-ran-accent font-mono">ran-kpi-anomaly-detection</span></p>
        <p>Each run logs: sample count, anomaly rate, anomaly score mean/std, classifier F1 (when labeled data available), and model artifacts. Training auto-runs daily at 02:00 UTC.</p>
      </div>
    </div>
  );
}


// ── Main Tab ──────────────────────────────────────────────────────────────────
export default function DataSources() {
  const qc = useQueryClient();
  const [mutError, setMutError] = useState<string | null>(null);

  const { data: status, isFetching } = useQuery({
    queryKey: ["sources-status"],
    queryFn: getAllSourcesStatus,
    refetchInterval: 10_000,
  });

  const { data: schedStatus } = useQuery({
    queryKey: ["scheduler-status"],
    queryFn: getTrainingStatus,
    refetchInterval: 30_000,
  });

  const onOk  = () => { setMutError(null); qc.invalidateQueries({ queryKey: ["sources-status"] }); };
  const onErr = (e: any) => setMutError(e?.response?.data?.detail || e?.response?.data?.error?.message || e?.message || "Action failed");

  const fwStart   = useMutation({ mutationFn: () => startFolderWatcher(), onSuccess: onOk, onError: onErr });
  const fwStop    = useMutation({ mutationFn: stopFolderWatcher,           onSuccess: onOk, onError: onErr });
  const snmpStart = useMutation({ mutationFn: startSNMP,                   onSuccess: onOk, onError: onErr });
  const snmpStop  = useMutation({ mutationFn: stopSNMP,                    onSuccess: onOk, onError: onErr });
  const kcStart   = useMutation({ mutationFn: () => startKafkaConsumer(),  onSuccess: onOk, onError: onErr });
  const kcStop    = useMutation({ mutationFn: stopKafkaConsumer,           onSuccess: onOk, onError: onErr });
  const kpStart   = useMutation({ mutationFn: () => startKafkaProducer(),  onSuccess: onOk, onError: onErr });
  const kpStop    = useMutation({ mutationFn: stopKafkaProducer,           onSuccess: onOk, onError: onErr });
  const urStart   = useMutation({ mutationFn: () => startUERANSIM(),       onSuccess: onOk, onError: onErr });
  const urStop    = useMutation({ mutationFn: stopUERANSIM,                onSuccess: onOk, onError: onErr });
  const simStart  = useMutation({ mutationFn: () => startSimulator(),      onSuccess: onOk, onError: onErr });
  const simStop   = useMutation({ mutationFn: stopSimulator,               onSuccess: onOk, onError: onErr });

  const anyPending = [fwStart, fwStop, snmpStart, snmpStop, kcStart, kcStop, kpStart, kpStop, urStart, urStop, simStart, simStop].some((m) => m.isPending);

  const fw   = status?.folder_watcher;
  const snmp = status?.snmp;

  return (
    <div className="p-6 space-y-6 fade-in">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <Wifi className="w-5 h-5 text-ran-accent" />
            Data Sources
          </h1>
          <p className="text-ran-muted text-sm mt-0.5">
            Manage real RAN data ingestion pipelines
          </p>
        </div>
        <button
          onClick={() => qc.invalidateQueries({ queryKey: ["sources-status"] })}
          className="p-2 rounded-lg bg-ran-card border border-ran-border text-ran-muted hover:text-ran-accent transition-colors"
        >
          <RefreshCw className={clsx("w-4 h-4", isFetching && "animate-spin")} />
        </button>
      </div>

      {/* Mutation error banner */}
      {mutError && (
        <div className="flex items-center justify-between gap-3 px-4 py-2.5 rounded-xl bg-ran-danger/10 border border-ran-danger/30 text-ran-danger text-xs">
          <span>{mutError}</span>
          <button onClick={() => setMutError(null)} className="text-ran-danger/60 hover:text-ran-danger">✕</button>
        </div>
      )}

      {/* Summary badges */}
      <div className="flex gap-3 flex-wrap">
        {[
          { label: "KPI Simulator",  running: status?.simulator?.running },
          { label: "Folder Watcher", running: fw?.running },
          { label: "SNMP Receiver",  running: snmp?.running },
          { label: "Kafka Consumer", running: status?.kafka_consumer?.running },
          { label: "Kafka Producer", running: status?.kafka_producer?.running },
          { label: "UERANSIM Bridge", running: status?.ueransim?.running },
        ].map(({ label, running }) => (
          <div key={label} className={clsx(
            "flex items-center gap-2 px-3 py-1.5 rounded-full text-xs border",
            running
              ? "bg-ran-success/10 border-ran-success/30 text-ran-success"
              : "bg-ran-surface border-ran-border text-ran-muted",
          )}>
            {running ? <CheckCircle2 className="w-3.5 h-3.5" /> : <XCircle className="w-3.5 h-3.5" />}
            {label}
          </div>
        ))}
      </div>

      <SimulatorCard
        status={status?.simulator}
        onStart={() => simStart.mutate()}
        onStop={() => simStop.mutate()}
        isPending={anyPending}
      />

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <FolderWatcherCard
          status={fw}
          onStart={() => fwStart.mutate()}
          onStop={() => fwStop.mutate()}
          isPending={anyPending}
        />
        <SNMPCard
          status={snmp}
          onStart={() => snmpStart.mutate()}
          onStop={() => snmpStop.mutate()}
          isPending={anyPending}
        />
      </div>

      <KafkaCard
        status={status}
        onConsumerStart={() => kcStart.mutate()}
        onConsumerStop={() => kcStop.mutate()}
        onProducerStart={() => kpStart.mutate()}
        onProducerStop={() => kpStop.mutate()}
        isPending={anyPending}
      />

      <UERANSIMCard
        status={status?.ueransim}
        onStart={() => urStart.mutate()}
        onStop={() => urStop.mutate()}
        isPending={anyPending}
      />

      <LiveDataCard schedStatus={schedStatus} />

      <MLflowCard />
    </div>
  );
}
