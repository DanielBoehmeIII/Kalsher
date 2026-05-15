"use client";

import { BarChart3 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Toaster, toast } from "sonner";
import type { ScanPayload } from "@/lib/types";
import { DashboardHeader } from "./DashboardHeader";
import { SourceHealth } from "./SourceHealth";
import { getCoverageTradeType, ModelCoverage } from "./ModelCoverage";
import type { ModelCoverageSelection } from "./ModelCoverage";
import { DomainCharts } from "./DomainCharts";
import { OpportunityTabs } from "./OpportunityTabs";
import { DiagnosticsSummary } from "./DiagnosticsSummary";
import { MetricsGrid } from "./MetricsGrid";
import { MissingEvidenceChart } from "./MissingEvidenceChart";
import { AdjustmentSourceChart } from "./AdjustmentSourceChart";
import { WhyNoTradesCard } from "./WhyNoTradesCard";
import { CommandPalette } from "./CommandPalette";
import { ErrorState } from "./ErrorState";
import { SkeletonDashboard } from "./SkeletonDashboard";
import { MarketTable } from "./MarketTable";
import { Badge, Panel } from "./ui-elements";
import { titleCase } from "@/lib/format";
import { API_BASE } from "@/lib/api";

async function fetchScan(): Promise<ScanPayload> {
  const response = await fetch(`${API_BASE}/scan`, { cache: "no-store" });
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.error ?? "Scan request failed");
  }
  return payload;
}

export function Dashboard() {
  const [payload, setPayload] = useState<ScanPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [coverageSelection, setCoverageSelection] = useState<ModelCoverageSelection | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const nextPayload = await fetchScan();
      setPayload(nextPayload);
      setLastUpdated(new Date(nextPayload.fetched_at ?? Date.now()));
      toast.success("Scan refreshed", {
        description: `${nextPayload.count ?? 0} markets, ${nextPayload.ranked_count ?? 0} ranked`,
      });
    } catch (scanError) {
      const message = scanError instanceof Error ? scanError.message : "Unable to reach backend";
      setError(message);
      toast.error("Refresh failed", { description: message });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (!autoRefresh) return;
    const interval = window.setInterval(refresh, 30000);
    return () => window.clearInterval(interval);
  }, [autoRefresh, refresh]);

  const statuses = payload?.data_source_status ?? {};
  const diagnosticMarkets = payload?.diagnostics ?? payload?.markets ?? [];
  const selectedCoverageMarkets = useMemo(() => {
    if (!coverageSelection) return [];
    return diagnosticMarkets.filter(
      (market) => market.domain === coverageSelection.domain && getCoverageTradeType(market) === coverageSelection.tradeType,
    );
  }, [coverageSelection, diagnosticMarkets]);

  return (
    <main className="min-h-screen overflow-hidden bg-slate-950 text-slate-100">
      <Toaster theme="dark" richColors position="top-right" />
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} payload={payload} onRefresh={refresh} />
      <div className="fixed inset-0 -z-10 bg-[radial-gradient(circle_at_top_left,rgba(8,145,178,0.22),transparent_28%),radial-gradient(circle_at_top_right,rgba(16,185,129,0.12),transparent_24%),linear-gradient(180deg,#020617,#0f172a_45%,#020617)]" />
      <div className="fixed inset-0 -z-10 bg-[linear-gradient(rgba(148,163,184,0.035)_1px,transparent_1px),linear-gradient(90deg,rgba(148,163,184,0.035)_1px,transparent_1px)] bg-[size:48px_48px]" />
      <div className="mx-auto flex max-w-[1800px] flex-col gap-5 px-4 py-5 md:px-6 lg:px-8">
        <DashboardHeader
          statuses={statuses}
          backendUrl={payload?.backend_url}
          lastUpdated={lastUpdated}
          loading={loading}
          autoRefresh={autoRefresh}
          onRefresh={refresh}
          onToggleAutoRefresh={() => setAutoRefresh((value) => !value)}
          onOpenCommandPalette={() => setPaletteOpen(true)}
        />

        {error ? <ErrorState error={error} /> : null}

        {loading && !payload ? <SkeletonDashboard /> : null}

        {payload ? (
          <>
            <MetricsGrid payload={payload} />

            <SourceHealth statuses={statuses} errors={payload.data_source_errors} />
            <WhyNoTradesCard payload={payload} />
            <ModelCoverage
              coverage={payload.model_coverage ?? []}
              markets={diagnosticMarkets}
              selected={coverageSelection}
              onSelectTradeType={setCoverageSelection}
            />
            {coverageSelection ? (
              <div className="grid gap-3">
                <Panel className="p-5">
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                    <div>
                      <h2 className="text-lg font-semibold text-white">Coverage Drilldown</h2>
                      <p className="mt-1 text-sm text-slate-500">
                        Showing all {titleCase(coverageSelection.tradeType)} markets routed to {titleCase(coverageSelection.domain)}.
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="info">{selectedCoverageMarkets.length} markets</Badge>
                      <button
                        type="button"
                        onClick={() => setCoverageSelection(null)}
                        className="rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2 text-sm text-slate-300 transition hover:text-cyan-100"
                      >
                        Clear
                      </button>
                    </div>
                  </div>
                </Panel>
                <MarketTable markets={selectedCoverageMarkets} diagnostics />
              </div>
            ) : null}
            <div className="grid gap-4 xl:grid-cols-2">
              <DomainCharts domainCounts={payload.domain_counts} statusCounts={payload.domain_model_status_counts} />
            </div>
            <div className="grid gap-4 xl:grid-cols-2">
              <MissingEvidenceChart counts={payload.missing_evidence_counts} />
              <AdjustmentSourceChart payload={payload} />
            </div>
            <DiagnosticsSummary payload={payload} />
            <OpportunityTabs payload={payload} />

            <Panel className="p-5">
              <div className="flex items-center gap-3">
                <BarChart3 className="h-5 w-5 text-cyan-300" />
                <div>
                  <h2 className="text-lg font-semibold text-white">External Evidence Routing</h2>
                  <p className="mt-1 text-sm text-slate-500">Optional adapters are visible and non-fatal when keys are missing.</p>
                </div>
              </div>
              {Object.keys(payload.external_evidence_status?.statuses ?? {}).length > 0 ? (
                <div className="mt-4 grid gap-2 md:grid-cols-2 xl:grid-cols-4">
                  {Object.entries(payload.external_evidence_status?.statuses ?? {}).map(([name, status]) => (
                    <div key={name} className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                      <div className="text-sm font-semibold text-white">{name}</div>
                      <div className="mt-1 text-xs uppercase text-slate-500">{status}</div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="mt-4 rounded-xl border border-white/10 bg-white/[0.03] p-4 text-sm text-slate-500">
                  No external evidence adapters were reported by the backend.
                </p>
              )}
            </Panel>
          </>
        ) : null}
      </div>
    </main>
  );
}
