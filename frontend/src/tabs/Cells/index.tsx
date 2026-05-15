import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Grid3X3, Search, ChevronUp, ChevronDown, ChevronsUpDown,
  ChevronLeft, ChevronRight,
} from "lucide-react";
import { listCells } from "../../api/client";
import type { Cell, Vendor } from "../../types";
import clsx from "clsx";
import CellDetail from "./CellDetail";

const VENDOR_COLORS: Record<string, string> = {
  ericsson: "text-sky-400  border-sky-400/30  bg-sky-400/10",
  nokia:    "text-emerald-400 border-emerald-400/30 bg-emerald-400/10",
  huawei:   "text-amber-400 border-amber-400/30 bg-amber-400/10",
};

type SortKey = "cell_id" | "vendor" | "last_seen";

export default function CellsTab() {
  // Filters
  const [vendorFilter, setVendorFilter] = useState<string>("");
  const [searchText, setSearchText]     = useState("");
  const [page, setPage]                 = useState(1);
  const [sortBy, setSortBy]             = useState<SortKey>("cell_id");
  const [sortDir, setSortDir]           = useState<"asc" | "desc">("asc");

  // Drill-down state
  const [selected, setSelected] = useState<Cell | null>(null);

  const pageSize = 20;

  const { data, isLoading, isError } = useQuery({
    queryKey: ["cells", vendorFilter, searchText, page, sortBy, sortDir],
    queryFn: () =>
      listCells({
        vendor:    vendorFilter || undefined,
        cell_id:   searchText  || undefined,
        page,
        page_size: pageSize,
        sort_by:   sortBy,
      }),
    placeholderData: (prev: any) => prev,
  });

  const _data = data as any;
  const cells: Cell[]        = _data?.items ?? (Array.isArray(_data) ? _data : []);
  const pagination           = _data?.pagination;
  const totalCells           = pagination?.total ?? cells.length;
  const totalPages           = pagination?.total_pages ?? 1;

  function toggleSort(key: SortKey) {
    if (sortBy === key) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(key);
      setSortDir("asc");
    }
    setPage(1);
  }

  function SortIcon({ col }: { col: SortKey }) {
    if (sortBy !== col) return <ChevronsUpDown className="w-3 h-3 opacity-30" />;
    return sortDir === "asc"
      ? <ChevronUp   className="w-3 h-3 text-ran-accent" />
      : <ChevronDown className="w-3 h-3 text-ran-accent" />;
  }

  return (
    <div className="flex h-full">
      {/* ── Main table ── */}
      <div className={clsx("flex-1 p-6 space-y-5 fade-in overflow-auto", selected && "lg:mr-0")}>

        {/* Header */}
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div>
            <h1 className="text-xl font-bold text-white flex items-center gap-2">
              <Grid3X3 className="w-5 h-5 text-ran-accent" />
              Cell Inventory
            </h1>
            <p className="text-ran-muted text-sm mt-0.5">
              {isLoading ? "Loading…" : `${totalCells.toLocaleString()} cells`}
            </p>
          </div>

          {/* Filter bar */}
          <div className="flex items-center gap-2 flex-wrap">
            {/* Search */}
            <div className="relative">
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-ran-muted pointer-events-none" />
              <input
                type="text"
                placeholder="Cell ID prefix…"
                value={searchText}
                onChange={(e) => { setSearchText(e.target.value); setPage(1); }}
                className="pl-8 pr-3 py-2 bg-ran-surface border border-ran-border rounded-lg
                           text-sm text-ran-text placeholder-ran-muted focus:outline-none focus:border-ran-accent w-44"
              />
            </div>

            {/* Vendor filter */}
            <select
              value={vendorFilter}
              onChange={(e) => { setVendorFilter(e.target.value); setPage(1); }}
              className="bg-ran-surface border border-ran-border rounded-lg px-3 py-2
                         text-sm text-ran-text focus:outline-none focus:border-ran-accent"
            >
              <option value="">All vendors</option>
              <option value="ericsson">Ericsson</option>
              <option value="nokia">Nokia</option>
              <option value="huawei">Huawei</option>
            </select>
          </div>
        </div>

        {/* Table */}
        <div className="bg-ran-card border border-ran-border rounded-xl overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-ran-border">
                {([
                  ["cell_id",   "Cell ID"],
                  ["vendor",    "Vendor"],
                  [null,        "Region"],
                  [null,        "Cluster"],
                  ["last_seen", "Last Seen"],
                ] as [SortKey | null, string][]).map(([key, label]) => (
                  <th
                    key={label}
                    className={clsx(
                      "px-4 py-3 text-left text-xs font-medium text-ran-muted uppercase tracking-wider",
                      key && "cursor-pointer hover:text-ran-text select-none"
                    )}
                    onClick={() => key && toggleSort(key)}
                  >
                    <span className="flex items-center gap-1.5">
                      {label}
                      {key && <SortIcon col={key} />}
                    </span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-ran-border">
              {isLoading && (
                <tr>
                  <td colSpan={5} className="px-4 py-12 text-center text-ran-muted text-sm">
                    Loading cells…
                  </td>
                </tr>
              )}
              {isError && (
                <tr>
                  <td colSpan={5} className="px-4 py-12 text-center text-ran-danger text-sm">
                    Failed to load cells.
                  </td>
                </tr>
              )}
              {!isLoading && cells.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-12 text-center text-ran-muted text-sm">
                    No cells match the current filters.
                  </td>
                </tr>
              )}
              {cells.map((cell) => {
                const isActive = selected?.cell_id === cell.cell_id && selected?.vendor === cell.vendor;
                return (
                  <tr
                    key={`${cell.cell_id}|${cell.vendor}`}
                    onClick={() => setSelected(isActive ? null : cell)}
                    className={clsx(
                      "cursor-pointer transition-colors",
                      isActive
                        ? "bg-ran-accent/10 border-l-2 border-l-ran-accent"
                        : "hover:bg-ran-surface"
                    )}
                  >
                    <td className="px-4 py-3 font-mono text-xs text-ran-text">{cell.cell_id}</td>
                    <td className="px-4 py-3">
                      <span className={clsx("text-[10px] px-2 py-0.5 rounded border capitalize font-medium", VENDOR_COLORS[cell.vendor])}>
                        {cell.vendor}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-xs text-ran-muted">{cell.region ?? "—"}</td>
                    <td className="px-4 py-3 text-xs text-ran-muted">{cell.cluster ?? "—"}</td>
                    <td className="px-4 py-3 text-xs text-ran-muted">
                      {cell.last_seen ? new Date(cell.last_seen).toLocaleString() : "—"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        {totalPages > 1 && (
          <div className="flex items-center justify-between text-sm text-ran-muted">
            <span>
              Page {page} of {totalPages} · {totalCells.toLocaleString()} total
            </span>
            <div className="flex items-center gap-1">
              <button
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={page <= 1}
                className="p-1.5 rounded-lg border border-ran-border hover:border-ran-accent
                           disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
              {Array.from({ length: Math.min(5, totalPages) }, (_, i) => {
                const pg = Math.max(1, Math.min(totalPages - 4, page - 2)) + i;
                return (
                  <button
                    key={pg}
                    onClick={() => setPage(pg)}
                    className={clsx(
                      "w-7 h-7 rounded-lg text-xs border transition-colors",
                      pg === page
                        ? "bg-ran-accent border-ran-accent text-white"
                        : "border-ran-border hover:border-ran-accent text-ran-muted"
                    )}
                  >
                    {pg}
                  </button>
                );
              })}
              <button
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={page >= totalPages}
                className="p-1.5 rounded-lg border border-ran-border hover:border-ran-accent
                           disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
              >
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* ── Detail drawer (slide-in panel) ── */}
      {selected && (
        <CellDetail
          cell={selected}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}
