"use client";

import { Activity, DatabaseZap, Power, RefreshCcw, Search, Server, Zap } from "lucide-react";
import { Badge, Panel, StatusDot, statusTone } from "./ui-elements";
import { timeLabel } from "@/lib/format";

export function DashboardHeader({
  statuses,
  backendUrl,
  lastUpdated,
  loading,
  autoRefresh,
  onRefresh,
  onToggleAutoRefresh,
  onOpenCommandPalette,
}: {
  statuses: Record<string, string>;
  backendUrl?: string;
  lastUpdated: Date | null;
  loading: boolean;
  autoRefresh: boolean;
  onRefresh: () => void;
  onToggleAutoRefresh: () => void;
  onOpenCommandPalette: () => void;
}) {
  return (
    <Panel className="overflow-hidden">
      <div className="relative">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_top_left,rgba(14,165,233,0.22),transparent_35%),radial-gradient(circle_at_top_right,rgba(16,185,129,0.16),transparent_30%)]" />
        <div className="relative flex flex-col gap-6 p-5 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex items-start gap-4">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-cyan-300/30 bg-cyan-400/10 text-cyan-200 shadow-lg shadow-cyan-950/30">
              <DatabaseZap className="h-7 w-7" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-3">
                <h1 className="text-2xl font-semibold text-white md:text-3xl">Kalsher</h1>
                <Badge tone="info">Market intelligence</Badge>
              </div>
              <p className="mt-1 text-sm text-slate-300">Kalshi event-contract intelligence</p>
              <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-slate-400">
                <span className="inline-flex items-center gap-2">
                  <Server className="h-3.5 w-3.5 text-slate-500" />
                  {backendUrl ?? "backend unknown"}
                </span>
                <span className="inline-flex items-center gap-2">
                  <Activity className="h-3.5 w-3.5 text-slate-500" />
                  Updated {timeLabel(lastUpdated)}
                </span>
              </div>
            </div>
          </div>

          <div className="flex flex-col gap-4 lg:items-end">
            <div className="flex flex-wrap gap-2">
              {["kalshi", "macro", "crypto", "snapshots"].map((source) => {
                const raw = statuses[source] ?? "unknown";
                const label = raw.toLowerCase().startsWith("disabled") ? "UNAVAILABLE" : raw.toUpperCase();
                return (
                  <Badge key={source} tone={statusTone(raw)}>
                    <StatusDot tone={statusTone(raw)} />
                    {source}: {label}
                  </Badge>
                );
              })}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={onOpenCommandPalette}
                className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-white/5 px-3 py-2 text-sm text-slate-200 transition hover:border-cyan-300/40 hover:bg-cyan-300/10"
              >
                <Search className="h-4 w-4 text-slate-400" />
                Command
              </button>
              <button
                type="button"
                onClick={onToggleAutoRefresh}
                className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-white/5 px-3 py-2 text-sm text-slate-200 transition hover:border-cyan-300/40 hover:bg-cyan-300/10"
              >
                <Power className={autoRefresh ? "h-4 w-4 text-emerald-300" : "h-4 w-4 text-slate-400"} />
                Auto-refresh {autoRefresh ? "on" : "off"}
              </button>
              <button
                type="button"
                onClick={onRefresh}
                disabled={loading}
                className="inline-flex items-center gap-2 rounded-xl border border-cyan-300/30 bg-cyan-400/15 px-3 py-2 text-sm font-semibold text-cyan-100 transition hover:bg-cyan-400/25 disabled:opacity-60"
              >
                {loading ? <Zap className="h-4 w-4 animate-pulse" /> : <RefreshCcw className="h-4 w-4" />}
                Refresh
              </button>
            </div>
          </div>
        </div>
      </div>
    </Panel>
  );
}
