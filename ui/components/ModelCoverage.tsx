"use client";

import {
  BadgeCheck,
  Bitcoin,
  CloudSun,
  Dumbbell,
  Factory,
  Film,
  Landmark,
  Microscope,
  Scale,
  SearchX,
  TrendingUp,
  Vote,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useMemo } from "react";
import type { ModelCoverage as Coverage, ScanMarket } from "@/lib/types";
import { titleCase } from "@/lib/format";
import { Badge, Panel, StatusDot, cn, statusTone } from "./ui-elements";

export type ModelCoverageSelection = {
  domain: string;
  tradeType: string;
};

const domainMeta: Record<string, { label: string; icon: LucideIcon }> = {
  sports: { label: "Sports", icon: Dumbbell },
  crypto: { label: "Crypto", icon: Bitcoin },
  "macro/economics": { label: "Macro", icon: TrendingUp },
  macro: { label: "Macro", icon: TrendingUp },
  "politics/elections": { label: "Politics", icon: Vote },
  "entertainment/culture": { label: "Culture", icon: Film },
  "weather/climate": { label: "Weather", icon: CloudSun },
  commodities: { label: "Commodities", icon: Factory },
  "financial/markets": { label: "Financial", icon: Landmark },
  "technology/science": { label: "Tech/Science", icon: Microscope },
  "legal/regulatory/geopolitical": { label: "Legal/Geo", icon: Scale },
  "general/unknown": { label: "Unknown", icon: SearchX },
};

const expectedDomains = [
  "sports",
  "crypto",
  "macro/economics",
  "politics/elections",
  "entertainment/culture",
  "weather/climate",
  "commodities",
  "financial/markets",
  "technology/science",
  "legal/regulatory/geopolitical",
  "general/unknown",
];

export function ModelCoverage({
  coverage,
  markets = [],
  selected,
  onSelectTradeType,
}: {
  coverage: Coverage[];
  markets?: ScanMarket[];
  selected?: ModelCoverageSelection | null;
  onSelectTradeType?: (selection: ModelCoverageSelection) => void;
}) {
  const byDomain = new Map(coverage.map((item) => [item.domain ?? "unknown", item]));
  const typeCountsByDomain = useMemo(() => groupTradeTypesByDomain(markets), [markets]);

  return (
    <Panel className="p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-white">Model Coverage</h2>
          <p className="mt-1 text-sm text-slate-500">Domain routing, evidence status, and adjustment activity</p>
        </div>
        <Badge tone="info">
          <BadgeCheck className="h-3.5 w-3.5" />
          {coverage.length} models observed
        </Badge>
      </div>
      <div className="mt-5 grid gap-3 md:grid-cols-2 xl:grid-cols-5">
        {expectedDomains.map((domain) => {
          const item = byDomain.get(domain);
          const meta = domainMeta[domain];
          const Icon = meta.icon;
          const markets = item?.markets ?? 0;
          const active = item?.active ?? 0;
          const adjusted = item?.nonzero_domain_adj ?? 0;
          const evaluated = item?.evaluated ?? 0;
          const status = active > 0 ? "active" : markets > 0 ? "inactive" : "missing";
          const tone = statusTone(status === "missing" ? "model_missing" : status);
          const pct = markets > 0 ? Math.min(100, Math.round((evaluated / markets) * 100)) : 0;
          const missing = item?.most_common_missing_evidence?.[0]?.[0] ?? "not observed";
          const tradeTypes = typeCountsByDomain.get(domain) ?? [];
          return (
            <div key={domain} className="rounded-2xl border border-white/10 bg-white/[0.03] p-4">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/10 bg-white/5 text-cyan-100">
                    <Icon className="h-5 w-5" />
                  </div>
                  <div>
                    <div className="text-sm font-semibold text-white">{meta.label}</div>
                    <div className="mt-1 text-[11px] text-slate-500">{titleCase(item?.model_name)}</div>
                  </div>
                </div>
                <StatusDot tone={tone} />
              </div>
              <div className="mt-4 grid grid-cols-3 gap-2 text-center">
                <MiniStat label="markets" value={markets} />
                <MiniStat label="active" value={active} />
                <MiniStat label="adj" value={adjusted} />
              </div>
              <div className="mt-4 h-1.5 rounded-full bg-slate-800">
                <div className="h-1.5 rounded-full bg-gradient-to-r from-cyan-400 to-emerald-400" style={{ width: `${pct}%` }} />
              </div>
              <div className="mt-3 flex items-center justify-between gap-2">
                <Badge tone={tone}>{status}</Badge>
                <span className="truncate text-xs text-slate-500" title={missing}>
                  {missing}
                </span>
              </div>
              <div className="mt-4 border-t border-white/10 pt-3">
                <div className="mb-2 text-[10px] font-semibold uppercase text-slate-500">Trade types</div>
                {tradeTypes.length > 0 ? (
                  <div className="flex max-h-24 flex-wrap gap-1.5 overflow-auto pr-1">
                    {tradeTypes.map(({ tradeType, count }) => {
                      const isSelected = selected?.domain === domain && selected.tradeType === tradeType;
                      return (
                        <button
                          key={tradeType}
                          type="button"
                          onClick={() => onSelectTradeType?.({ domain, tradeType })}
                          className={cn(
                            "inline-flex items-center gap-1 rounded-full border px-2 py-1 text-[11px] font-semibold uppercase transition",
                            isSelected
                              ? "border-cyan-300/50 bg-cyan-300/15 text-cyan-100"
                              : "border-white/10 bg-black/20 text-slate-300 hover:border-cyan-300/30 hover:text-cyan-100",
                          )}
                        >
                          <span className="max-w-[9rem] truncate">{titleCase(tradeType)}</span>
                          <span className="text-slate-500">{count}</span>
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <div className="text-xs text-slate-600">No typed markets</div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </Panel>
  );
}

function groupTradeTypesByDomain(markets: ScanMarket[]) {
  const byDomain = new Map<string, Map<string, number>>();
  for (const market of markets) {
    const domain = market.domain ?? "unknown";
    const tradeType = getTradeType(market);
    if (!byDomain.has(domain)) {
      byDomain.set(domain, new Map());
    }
    const typeCounts = byDomain.get(domain);
    typeCounts?.set(tradeType, (typeCounts.get(tradeType) ?? 0) + 1);
  }
  return new Map(
    Array.from(byDomain.entries()).map(([domain, typeCounts]) => [
      domain,
      Array.from(typeCounts.entries())
        .map(([tradeType, count]) => ({ tradeType, count }))
        .sort((a, b) => b.count - a.count || a.tradeType.localeCompare(b.tradeType)),
    ]),
  );
}

export function getCoverageTradeType(market: ScanMarket) {
  return getTradeType(market);
}

function getTradeType(market: ScanMarket) {
  return market.parsed_market_type ?? market.entertainment_metric ?? market.sports_form ?? market.market_type ?? "unknown";
}

function MiniStat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl bg-black/20 p-2">
      <div className="text-sm font-semibold text-white">{value}</div>
      <div className="text-[10px] uppercase text-slate-500">{label}</div>
    </div>
  );
}
