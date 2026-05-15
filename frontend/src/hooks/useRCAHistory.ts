import { useCallback, useState } from "react";
import type { RCAReport } from "../types";

const STORAGE_KEY = "ran-rca-history";
const MAX_ENTRIES = 30;

export interface RCAHistoryEntry {
  id:                 string;
  ts:                 string;
  cell_id:            string;
  vendor:             string;
  llm:                string;
  root_cause:         string;
  severity:           string | null;
  confidence:         string | null;
  overall_confidence: number;
  category:           string;
  report:             RCAReport;
}

function load(): RCAHistoryEntry[] {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "[]");
  } catch {
    return [];
  }
}

function save(entries: RCAHistoryEntry[]) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(entries.slice(0, MAX_ENTRIES)));
  } catch { /* storage full — ignore */ }
}

export function useRCAHistory() {
  const [history, setHistory] = useState<RCAHistoryEntry[]>(load);

  const addEntry = useCallback((entry: Omit<RCAHistoryEntry, "id" | "ts">) => {
    const full: RCAHistoryEntry = {
      id: Math.random().toString(36).slice(2, 10),
      ts: new Date().toISOString(),
      ...entry,
    };
    setHistory((prev) => {
      const next = [full, ...prev].slice(0, MAX_ENTRIES);
      save(next);
      return next;
    });
  }, []);

  const clearHistory = useCallback(() => {
    localStorage.removeItem(STORAGE_KEY);
    setHistory([]);
  }, []);

  const entriesForCell = useCallback(
    (cell_id: string, vendor: string) =>
      history.filter((e) => e.cell_id === cell_id && e.vendor === vendor),
    [history]
  );

  return { history, addEntry, clearHistory, entriesForCell };
}
