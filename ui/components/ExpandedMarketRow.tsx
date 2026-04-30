"use client";

import type { ScanMarket } from "@/lib/types";
import { formatCompact, formatList, formatNumber, formatPercent, formatSignedPercent } from "@/lib/format";

export function ExpandedMarketRow({ item }: { item: ScanMarket }) {
  const values = [
    ["domain_adj", formatSignedPercent(item.domain_signal_adjustment ?? item.domain_adj)],
    ["snapshot_adj", formatSignedPercent(item.snapshot_signal_adjustment ?? item.snapshot_adj)],
    ["microstructure_adj", formatSignedPercent(item.microstructure_signal_adjustment ?? item.microstructure_adj)],
    ["total_adj", formatSignedPercent(item.total_signal_adjustment ?? item.total_adj ?? item.signal_adjustment)],
    ["domain_signal_status", item.domain_signal_status ?? "-"],
    ["snapshot_signal_status", item.snapshot_signal_status ?? "-"],
    ["prior_snapshot_count", formatNumber(item.prior_snapshot_count, 0)],
    ["previous_p_market", formatPercent(item.previous_p_market ?? item.signal_inputs?.previous_p_market)],
    ["momentum", formatSignedPercent(item.momentum ?? item.signal_inputs?.momentum)],
    ["rolling_mean", formatPercent(item.rolling_mean ?? item.signal_inputs?.rolling_mean)],
    ["rolling_std", formatPercent(item.rolling_std ?? item.signal_inputs?.rolling_std)],
    ["deviation", formatSignedPercent(item.deviation ?? item.signal_inputs?.deviation)],
    ["quote_source", item.quote_source ?? "-"],
    ["quote_reason", item.quote_reason ?? "-"],
    ["parsed_market_type", item.parsed_market_type ?? "-"],
    ["sports_form", item.sports_form ?? "-"],
    ["leg_count", formatNumber(item.sports_legs_count, 0)],
    ["complexity_score", formatNumber(item.sports_complexity_score, 2)],
    ["volume", formatCompact(item.volume)],
    ["position_size", formatNumber(item.position_size, 0)],
  ];

  return (
    <div className="grid gap-4 rounded-2xl border border-white/10 bg-black/25 p-4">
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-5">
        {values.map(([label, value]) => (
          <div key={label} className="rounded-xl bg-white/[0.03] p-3">
            <div className="text-[10px] uppercase text-slate-500">{label}</div>
            <div className="mt-1 break-words text-sm font-semibold text-slate-100">{value}</div>
          </div>
        ))}
      </div>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <TextBlock label="participants" value={formatList(item.sports_participants)} />
        <TextBlock label="evidence used" value={formatList(item.evidence_sources_used)} />
        <TextBlock label="missing evidence" value={formatList(item.missing_evidence_sources)} />
        <TextBlock label="thresholds" value={formatList(item.sports_thresholds)} />
      </div>
      <div className="grid gap-3 md:grid-cols-3">
        <TextBlock label="adjustment reason" value={item.adjustment_reason ?? "-"} />
        <TextBlock label="missing data reason" value={item.missing_data_reason ?? "-"} />
        <TextBlock label="confidence rationale" value={item.confidence_rationale ?? "-"} />
      </div>
    </div>
  );
}

function TextBlock({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-[10px] uppercase text-slate-500">{label}</div>
      <p className="mt-1 text-xs leading-5 text-slate-300">{value}</p>
    </div>
  );
}
