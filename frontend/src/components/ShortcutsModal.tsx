import React, { useEffect } from "react";
import { X, Keyboard } from "lucide-react";

const SHORTCUTS = [
  { key: "?",   desc: "Show this shortcuts panel" },
  { key: "1",   desc: "Dashboard (home)" },
  { key: "2",   desc: "Real-Time KPIs" },
  { key: "3",   desc: "Cell Inventory" },
  { key: "4",   desc: "Cell Network Map" },
  { key: "5",   desc: "Alerts Panel" },
  { key: "6",   desc: "Root Cause Analysis" },
  { key: "7",   desc: "Prediction" },
  { key: "8",   desc: "AI Copilot" },
  { key: "Esc", desc: "Close this dialog" },
];

export function ShortcutsModal({ onClose }: { onClose: () => void }) {
  useEffect(() => {
    const handle = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="bg-ran-surface border border-ran-border rounded-2xl p-6 w-88 shadow-2xl fade-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between mb-5">
          <h3 className="text-sm font-semibold text-ran-text flex items-center gap-2">
            <Keyboard className="w-4 h-4 text-ran-accent" />
            Keyboard Shortcuts
          </h3>
          <button onClick={onClose} className="text-ran-muted hover:text-ran-text transition-colors">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="space-y-2.5">
          {SHORTCUTS.map(({ key, desc }) => (
            <div key={key} className="flex items-center justify-between gap-4">
              <span className="text-xs text-ran-muted">{desc}</span>
              <kbd className="flex-shrink-0 px-2 py-0.5 rounded-md bg-ran-card border border-ran-border text-ran-text font-mono text-[11px] min-w-[28px] text-center">
                {key}
              </kbd>
            </div>
          ))}
        </div>

        <p className="mt-5 text-[10px] text-ran-muted text-center">
          Shortcuts are disabled when typing in inputs
        </p>
      </div>
    </div>
  );
}
