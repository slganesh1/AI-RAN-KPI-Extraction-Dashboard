import React, { useState, useCallback } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Wifi, Activity, Bell, Search, TrendingUp, LogOut, Radio,
  ChevronRight, Upload, Grid3X3, BotMessageSquare, Sun, Moon,
  Menu, X, Keyboard, LayoutDashboard, Map, Shield, BarChart2,
  Circle,
} from "lucide-react";
import { useAuthStore } from "../store/auth";
import { useThemeStore } from "../store/theme";
import { useKeyboardShortcuts } from "../hooks/useKeyboardShortcuts";
import { ShortcutsModal } from "./ShortcutsModal";
import { getHealthStatus } from "../api/client";
import clsx from "clsx";

const NAV_ITEMS = [
  { path: "/",           label: "Dashboard",    icon: LayoutDashboard, badge: null,     end: true  },
  { path: "/realtime",   label: "Real-Time",    icon: Activity,        badge: null,     end: false },
  { path: "/cells",      label: "Cells",        icon: Grid3X3,         badge: null,     end: false },
  { path: "/map",        label: "Cell Map",     icon: Map,             badge: null,     end: false },
  { path: "/alerts",     label: "Alerts",       icon: Bell,            badge: "alerts", end: false },
  { path: "/rca",        label: "RCA",          icon: Search,          badge: null,     end: false },
  { path: "/prediction", label: "Prediction",   icon: TrendingUp,      badge: null,     end: false },
  { path: "/copilot",    label: "AI Copilot",   icon: BotMessageSquare,badge: null,     end: false },
  { path: "/upload",     label: "Ingest",       icon: Upload,          badge: null,     end: false },
  { path: "/data-sources",label: "Data Sources",icon: Wifi,            badge: null,     end: false },
  { path: "/grafana",    label: "Grafana",      icon: BarChart2,       badge: null,     end: false },
  { path: "/admin",      label: "Admin",        icon: Shield,          badge: null,     end: false },
];

// ── Health badge ──────────────────────────────────────────────────────────────

function serviceDot(ok: boolean) {
  return (
    <span className={clsx(
      "inline-block w-1.5 h-1.5 rounded-full flex-shrink-0",
      ok ? "bg-ran-success" : "bg-ran-danger"
    )} />
  );
}

function HealthBadge({ health }: { health: any }) {
  if (!health) {
    return (
      <div className="flex items-center gap-2">
        <Circle className="w-1.5 h-1.5 text-ran-muted" />
        <span className="text-[11px] text-ran-muted">Connecting…</span>
      </div>
    );
  }

  const storage = health.storage || {};
  const streaming = health.streaming || {};

  const influxOk  = typeof storage.influxdb === "string" && storage.influxdb !== "error";
  const redisOk   = storage.redis === "ok";
  const kafkaOk   = streaming.kafka_consumer?.status === "running"
                 || streaming.kafka_consumer?.connected === true
                 || streaming.kafka_consumer === "running";
  const backendOk = health.status === "ok";

  const allOk = backendOk && influxOk;

  const services = [
    { label: "Backend",  ok: backendOk },
    { label: "InfluxDB", ok: influxOk  },
    { label: "Redis",    ok: redisOk   },
    { label: "Kafka",    ok: kafkaOk   },
  ];

  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-2 mb-1">
        <div className={clsx("w-2 h-2 rounded-full", allOk ? "bg-ran-success live-dot" : "bg-ran-warning")} />
        <span className="text-[11px] text-ran-muted">
          {allOk ? "All systems live" : "Degraded"} · 30s
        </span>
      </div>
      <div className="grid grid-cols-2 gap-x-3 gap-y-1">
        {services.map(({ label, ok }) => (
          <div key={label} className="flex items-center gap-1.5">
            {serviceDot(ok)}
            <span className="text-[10px] text-ran-muted">{label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ── Layout ────────────────────────────────────────────────────────────────────

interface LayoutProps {
  children: React.ReactNode;
  alertCount?: number;
}

export default function Layout({ children, alertCount = 0 }: LayoutProps) {
  const { user, logout }       = useAuthStore();
  const { theme, toggle }      = useThemeStore();
  const navigate               = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [showShortcuts, setShowShortcuts] = useState(false);

  const handleLogout = () => { logout(); navigate("/login"); };
  const closeSidebar = () => setSidebarOpen(false);

  const onShowShortcuts = useCallback(() => setShowShortcuts(true), []);
  useKeyboardShortcuts({ onShowShortcuts });

  const { data: health } = useQuery({
    queryKey: ["health-status"],
    queryFn: getHealthStatus,
    refetchInterval: 30_000,
    retry: false,
  });

  const SidebarContent = () => (
    <>
      {/* Logo */}
      <div className="px-4 py-5 border-b border-ran-border">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-ran-accent/20 border border-ran-accent/30 flex items-center justify-center">
            <Radio className="w-4 h-4 text-ran-accent" />
          </div>
          <div className="flex-1">
            <p className="text-ran-text text-sm font-bold leading-none">AI-RAN</p>
            <p className="text-ran-muted text-[10px] mt-0.5">KPI Dashboard</p>
          </div>
          {/* Mobile close */}
          <button
            className="md:hidden text-ran-muted hover:text-ran-text"
            onClick={closeSidebar}
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Health badge */}
      <div className="px-4 py-2.5 border-b border-ran-border">
        <HealthBadge health={health} />
      </div>

      {/* Navigation */}
      <nav className="flex-1 px-3 py-4 space-y-0.5 overflow-y-auto">
        {NAV_ITEMS.map(({ path, label, icon: Icon, badge, end }) => (
          <NavLink
            key={path}
            to={path}
            end={end}
            onClick={closeSidebar}
            className={({ isActive }) =>
              clsx(
                "flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-all group",
                isActive
                  ? "bg-ran-accent/15 text-ran-accent border border-ran-accent/20"
                  : "text-ran-muted hover:text-ran-text hover:bg-ran-card"
              )
            }
          >
            <Icon className="w-4 h-4 flex-shrink-0" />
            <span className="flex-1">{label}</span>
            {badge === "alerts" && alertCount > 0 && (
              <span className="text-[10px] bg-ran-danger text-white rounded-full px-1.5 py-0.5 font-medium">
                {alertCount > 99 ? "99+" : alertCount}
              </span>
            )}
            <ChevronRight className="w-3 h-3 opacity-0 group-hover:opacity-50 transition-opacity" />
          </NavLink>
        ))}
      </nav>

      {/* Vendor tags */}
      <div className="px-4 py-3 border-t border-ran-border">
        <p className="text-[10px] text-ran-muted mb-2 uppercase tracking-wider">Vendors</p>
        <div className="flex flex-wrap gap-1.5">
          {["Ericsson", "Nokia", "Huawei"].map((v) => (
            <span key={v} className="text-[10px] px-2 py-0.5 rounded border border-ran-border text-ran-muted">
              {v}
            </span>
          ))}
        </div>
      </div>

      {/* Theme toggle + shortcuts */}
      <div className="px-4 py-3 border-t border-ran-border flex items-center gap-2">
        <button
          onClick={toggle}
          title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          className="flex items-center gap-2 flex-1 px-2 py-1.5 rounded-lg text-ran-muted
                     hover:text-ran-text hover:bg-ran-card transition-colors text-xs"
        >
          {theme === "dark"
            ? <><Sun className="w-3.5 h-3.5" /> Light mode</>
            : <><Moon className="w-3.5 h-3.5" /> Dark mode</>
          }
        </button>
        <button
          onClick={() => setShowShortcuts(true)}
          title="Keyboard shortcuts (?)"
          className="p-1.5 rounded-lg text-ran-muted hover:text-ran-text hover:bg-ran-card transition-colors"
        >
          <Keyboard className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* User */}
      <div className="px-4 py-4 border-t border-ran-border">
        <div className="flex items-center gap-2.5">
          <div className="w-7 h-7 rounded-full bg-ran-accent/20 border border-ran-accent/30
                          flex items-center justify-center text-ran-accent text-xs font-bold">
            {user?.username?.[0]?.toUpperCase()}
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-xs text-ran-text font-medium truncate">{user?.username}</p>
            <p className="text-[10px] text-ran-muted capitalize">{user?.role}</p>
          </div>
          <button
            onClick={handleLogout}
            className="text-ran-muted hover:text-ran-danger transition-colors"
            title="Logout"
          >
            <LogOut className="w-4 h-4" />
          </button>
        </div>
      </div>
    </>
  );

  return (
    <div className="flex h-screen bg-ran-bg overflow-hidden">

      {/* ── Desktop sidebar ── */}
      <aside className="hidden md:flex w-56 flex-shrink-0 bg-ran-surface border-r border-ran-border flex-col">
        <SidebarContent />
      </aside>

      {/* ── Mobile sidebar overlay ── */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-40 md:hidden"
          onClick={closeSidebar}
        >
          <div className="absolute inset-0 bg-black/50 backdrop-blur-sm" />
          <aside
            className="absolute left-0 top-0 bottom-0 w-64 bg-ran-surface border-r border-ran-border
                       flex flex-col slide-in"
            onClick={(e) => e.stopPropagation()}
          >
            <SidebarContent />
          </aside>
        </div>
      )}

      {/* ── Main ── */}
      <div className="flex-1 flex flex-col overflow-hidden">
        {/* Mobile top bar */}
        <div className="md:hidden flex items-center gap-3 px-4 py-3 border-b border-ran-border bg-ran-surface">
          <button
            onClick={() => setSidebarOpen(true)}
            className="text-ran-muted hover:text-ran-text transition-colors"
          >
            <Menu className="w-5 h-5" />
          </button>
          <div className="flex items-center gap-2">
            <Radio className="w-4 h-4 text-ran-accent" />
            <span className="text-sm font-bold text-ran-text">AI-RAN</span>
          </div>
          {/* Mobile health summary */}
          <div className="ml-auto flex items-center gap-1.5">
            {health && (
              <span className={clsx(
                "text-[10px] font-medium",
                health.status === "ok" ? "text-ran-success" : "text-ran-warning"
              )}>
                {health.status === "ok" ? "● Live" : "● Degraded"}
              </span>
            )}
            {alertCount > 0 && (
              <span className="text-[10px] bg-ran-danger text-white rounded-full px-2 py-0.5 font-medium">
                {alertCount > 99 ? "99+" : alertCount}
              </span>
            )}
          </div>
        </div>

        <main className="flex-1 overflow-auto">
          {children}
        </main>
      </div>

      {/* Keyboard shortcuts modal */}
      {showShortcuts && <ShortcutsModal onClose={() => setShowShortcuts(false)} />}
    </div>
  );
}
