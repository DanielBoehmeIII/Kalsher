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
import type { ModelCoverage as Coverage } from "@/lib/types";
import { titleCase } from "@/lib/format";
import { Badge, Panel, StatusDot, statusTone } from "./ui-elements";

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

export function ModelCoverage({ coverage }: { coverage: Coverage[] }) {
  const byDomain = new Map(coverage.map((item) => [item.domain ?? "unknown", item]));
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
            </div>
          );
        })}
      </div>
    </Panel>
  );
}

function MiniStat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-xl bg-black/20 p-2">
      <div className="text-sm font-semibold text-white">{value}</div>
      <div className="text-[10px] uppercase text-slate-500">{label}</div>
    </div>
  );
}
