"use client";

import clsx from "clsx";
import { Activity, BarChart3, Gauge, Target, TimerReset } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useMemo, useState } from "react";
import type { ScanMarket, ScanPayload } from "@/lib/types";
import { formatPercent, formatSignedPercent } from "@/lib/format";
import { Badge, Panel, signalTone } from "./ui-elements";
import { EmptyState } from "./EmptyState";
import { MarketTable } from "./MarketTable";

export function OpportunityTabs({ payload }: { payload: ScanPayload }) {
  const [tab, setTab] = useState<"opportunities" | "nearMisses" | "watchlist" | "diagnostics">("opportunities");
  const markets = payload.diagnostics ?? payload.markets ?? [];
  const ranked = payload.top_opportunities ?? payload.ranked_markets ?? [];
  const nearMisses = payload.near_misses ?? [];
  const tradeable = ranked.filter((item) => item.tradeable);
  const watchlist = useMemo(
    () =>
      markets
        .filter((item) => item.status === "ok" && !item.tradeable && item.edge != null && Math.abs(item.edge) > 0)
        .sort((a, b) => Math.abs(b.edge ?? 0) - Math.abs(a.edge ?? 0))
        .slice(0, 24),
    [markets],
  );
  const blockers = Object.entries(payload.missing_evidence_counts ?? {});

  return (
    <Panel className="p-5">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 className="text-lg font-semibold text-white">Market Workbench</h2>
          <p className="mt-1 text-sm text-slate-500">Trade candidates, live edges, and diagnostics</p>
        </div>
        <div className="flex rounded-2xl border border-white/10 bg-black/20 p-1">
          <TabButton active={tab === "opportunities"} onClick={() => setTab("opportunities")} icon={Target} label="Top Opportunities" />
          <TabButton active={tab === "nearMisses"} onClick={() => setTab("nearMisses")} icon={TimerReset} label="Closest Edges" />
          <TabButton active={tab === "watchlist"} onClick={() => setTab("watchlist")} icon={Activity} label="Watchlist" />
          <TabButton active={tab === "diagnostics"} onClick={() => setTab("diagnostics")} icon={BarChart3} label="Diagnostics" />
        </div>
      </div>

      <div className="mt-5">
        {tab === "opportunities" ? (
          tradeable.length > 0 ? (
            <div className="grid gap-3">
              {tradeable.map((item) => <OpportunityCard key={item.market_id} item={item} />)}
            </div>
          ) : (
            <EmptyState
              title="No trade cleared cost-adjusted threshold"
              description="The scanner found live model inputs, but no ranked market currently clears quote quality, liquidity, required edge, and cost thresholds."
              blockers={blockers}
            />
          )
        ) : null}
        {tab === "nearMisses" ? (
          nearMisses.length > 0 ? (
            <div className="grid gap-3">
              {nearMisses.map((item) => <NearMissCard key={item.market_id} item={item} />)}
            </div>
          ) : (
            <EmptyState title="No closest edges yet" description="No non-tradeable market currently has a valid market price, model output, edge, and required edge." />
          )
        ) : null}
        {tab === "watchlist" ? (
          watchlist.length > 0 ? (
            <div className="grid gap-3">
              {watchlist.map((item) => <WatchlistCard key={item.market_id} item={item} />)}
            </div>
          ) : (
            <EmptyState title="No non-tradeable live edges" description="There are no markets with non-zero model edge outside the ranked opportunity set in this scan." />
          )
        ) : null}
        {tab === "diagnostics" ? <MarketTable markets={markets} diagnostics /> : null}
      </div>
    </Panel>
  );
}

function TabButton({
  active,
  onClick,
  icon: Icon,
  label,
}: {
  active: boolean;
  onClick: () => void;
  icon: LucideIcon;
  label: string;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={clsx(
        "inline-flex items-center gap-2 rounded-xl px-3 py-2 text-sm transition",
        active ? "bg-cyan-300/15 text-cyan-100" : "text-slate-400 hover:bg-white/5 hover:text-slate-100",
      )}
    >
      <Icon className="h-4 w-4" />
      <span className="hidden sm:inline">{label}</span>
    </button>
  );
}

function OpportunityCard({ item }: { item: ScanMarket }) {
  return (
    <div className="rounded-2xl border border-emerald-300/20 bg-emerald-400/[0.04] p-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="font-medium text-white">{item.title ?? item.market_id}</div>
          <div className="mt-1 font-mono text-xs text-slate-500">{item.market_id}</div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Badge tone={signalTone(item.signal)}>{item.signal}</Badge>
          <Badge tone="success">edge {formatSignedPercent(item.edge)}</Badge>
          <Badge tone="info">req {formatPercent(item.required_edge)}</Badge>
        </div>
      </div>
      <EdgeProgress item={item} />
    </div>
  );
}

function WatchlistCard({ item }: { item: ScanMarket }) {
  const source =
    Math.abs(item.domain_signal_adjustment ?? 0) > 0
      ? "domain"
      : Math.abs(item.snapshot_signal_adjustment ?? 0) > 0
        ? "snapshot"
        : Math.abs(item.microstructure_signal_adjustment ?? 0) > 0
          ? "microstructure"
          : "combined";
  return (
    <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="line-clamp-2 font-medium text-white">{item.title ?? item.market_id}</div>
          <div className="mt-1 font-mono text-xs text-slate-500">{item.market_id}</div>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          <Badge tone={signalTone(item.signal)}>{item.signal}</Badge>
          <Badge tone="warning">{source}</Badge>
          <Badge tone="neutral">req {formatPercent(item.required_edge ?? item.signal_inputs?.required_edge)}</Badge>
        </div>
      </div>
      <EdgeProgress item={item} />
      <p className="mt-3 line-clamp-2 text-xs leading-5 text-slate-500">{item.reason ?? item.domain_explanation}</p>
    </div>
  );
}

function NearMissCard({ item }: { item: ScanMarket }) {
  const missing = item.missing_evidence_sources ?? item.domain_missing_evidence ?? [];
  const improvements = item.what_would_improve ?? [];
  return (
    <div className="rounded-2xl border border-amber-300/20 bg-amber-400/[0.04] p-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="line-clamp-2 font-medium text-white">{item.title ?? item.market_id}</div>
          <div className="mt-1 flex flex-wrap gap-2 text-xs text-slate-500">
            <span className="font-mono">{item.market_id}</span>
            <span>{item.domain ?? item.internal_domain}</span>
            {item.p_market != null ? <span>market {formatPercent(item.p_market)}</span> : null}
            {item.p_model != null ? <span>model {formatPercent(item.p_model)}</span> : null}
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          <Badge tone={signalTone(item.signal)}>{item.signal ?? "HOLD"}</Badge>
          <Badge tone="warning">score {(item.rank_score ?? 0).toFixed(1)}</Badge>
          <Badge tone="info">ratio {((item.edge_ratio ?? 0) * 100).toFixed(0)}%</Badge>
        </div>
      </div>
      <EdgeProgress item={item} />
      <div className="mt-3 grid gap-3 text-xs leading-5 text-slate-400 md:grid-cols-3">
        <div>
          <div className="text-slate-500">Blocker</div>
          <div className="text-slate-300">{item.blocker_reason ?? item.reason ?? "below threshold"}</div>
        </div>
        <div>
          <div className="text-slate-500">Missing Evidence</div>
          <div>{missing.length ? missing.slice(0, 4).join(", ") : "none reported"}</div>
        </div>
        <div>
          <div className="text-slate-500">What Would Improve This?</div>
          <div>{improvements.length ? improvements.slice(0, 5).join(", ") : "stronger edge or tighter market"}</div>
        </div>
      </div>
    </div>
  );
}

function EdgeProgress({ item }: { item: ScanMarket }) {
  const edge = Math.abs(item.edge ?? 0);
  const required = Math.abs(item.required_edge ?? item.signal_inputs?.required_edge ?? 0);
  const pct = required > 0 ? Math.min(100, (edge / required) * 100) : 0;
  const cleared = required > 0 && edge >= required;
  const close = required > 0 && edge >= required * 0.75;
  const color = cleared
    ? "from-emerald-400 to-emerald-300"
    : close
      ? "from-amber-400 to-cyan-300"
      : "from-slate-500 to-slate-400";
  return (
    <div className="mt-4">
      <div className="flex items-center justify-between text-xs text-slate-500">
        <span className="inline-flex items-center gap-1"><Gauge className="h-3.5 w-3.5" /> edge {formatSignedPercent(item.edge)}</span>
        <span>{pct.toFixed(0)}% of required</span>
      </div>
      <div className="mt-2 h-2 rounded-full bg-slate-800">
        <div className={`h-2 rounded-full bg-gradient-to-r ${color}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
