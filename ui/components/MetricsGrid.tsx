"use client";

import {
  Activity,
  AlertTriangle,
  BadgeCheck,
  CircleDollarSign,
  Database,
  Layers3,
  Radar,
  ShieldCheck,
} from "lucide-react";
import type { ScanPayload } from "@/lib/types";
import { MetricCard } from "./MetricCard";

export function MetricsGrid({ payload }: { payload: ScanPayload }) {
  const metrics = [
    { icon: Database, label: "Markets fetched", value: payload.markets_fetched, helper: "Raw Kalshi contracts retrieved", tone: "info" as const },
    { icon: Layers3, label: "Live models", value: payload.live_models, helper: "Rows with model pipeline output", tone: "success" as const },
    { icon: ShieldCheck, label: "Rankable quotes", value: payload.rankable_quotes, helper: "Usable and not junk-wide", tone: "success" as const },
    { icon: CircleDollarSign, label: "Tradeable", value: payload.tradeable_count, helper: "Cleared cost-adjusted threshold", tone: (payload.tradeable_count ?? 0) > 0 ? "success" as const : "neutral" as const },
    { icon: BadgeCheck, label: "Usable quotes", value: payload.usable_quotes, helper: "Markets with valid live price", tone: "info" as const },
    { icon: Activity, label: "Active markets", value: payload.active_markets, helper: "Open or active contracts", tone: "info" as const },
    { icon: AlertTriangle, label: "Unsupported", value: payload.unsupported_domain_count, helper: "Fallback domain model rows", tone: (payload.unsupported_domain_count ?? 0) > 0 ? "warning" as const : "success" as const },
    { icon: Radar, label: "Any adjustment", value: payload.markets_with_any_adjustment, helper: "Domain, snapshot, or microstructure", tone: "info" as const },
  ];

  return (
    <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {metrics.map((metric) => (
        <MetricCard key={metric.label} {...metric} />
      ))}
    </section>
  );
}
