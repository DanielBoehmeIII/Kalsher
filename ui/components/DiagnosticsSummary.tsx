"use client";

import { AlertTriangle, Film, KeyRound, SearchX, ShieldQuestion } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import type { ScanPayload } from "@/lib/types";
import { titleCase } from "@/lib/format";
import { Badge, Panel, statusTone } from "./ui-elements";

export function DiagnosticsSummary({ payload }: { payload: ScanPayload }) {
  const missingEvidence = Object.entries(payload.missing_evidence_counts ?? {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, 8);
  const missingModels = Object.entries(payload.missing_model_counts ?? {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6);
  const unknownTokens = (payload.most_common_unknown_tokens ?? []).slice(0, 8);
  const unclassified = (payload.unclassified_examples ?? []).slice(0, 4);
  const entertainmentMissing = Object.entries(payload.entertainment_missing_evidence_counts ?? {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6);
  const entertainmentProviders = Object.entries(payload.entertainment_provider_status_by_source ?? {}).slice(0, 6);
  const entertainmentExamples = (payload.entertainment_unsupported_contract_examples ?? payload.entertainment_discovery_examples ?? []).slice(0, 4);
  const hasDiagnostics =
    missingEvidence.length > 0 ||
    missingModels.length > 0 ||
    unknownTokens.length > 0 ||
    unclassified.length > 0;
  const hasEntertainmentDiagnostics =
    Boolean(payload.entertainment_market_count) ||
    Boolean(payload.entertainment_discovered_count) ||
    entertainmentMissing.length > 0 ||
    entertainmentProviders.length > 0 ||
    entertainmentExamples.length > 0;

  return (
    <Panel className="p-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 className="text-lg font-semibold text-white">Coverage Diagnostics</h2>
          <p className="mt-1 text-sm text-slate-500">Missing evidence, fallback routing, and classifier gaps</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Badge tone={payload.unsupported_domain_count ? "warning" : "success"}>
            <ShieldQuestion className="h-3.5 w-3.5" />
            unsupported {payload.unsupported_domain_count ?? 0}
          </Badge>
          <Badge tone={missingEvidence.length > 0 ? "warning" : "success"}>
            <KeyRound className="h-3.5 w-3.5" />
            evidence gaps {missingEvidence.length}
          </Badge>
        </div>
      </div>

      {hasDiagnostics ? (
        <div className="mt-5 grid gap-4 xl:grid-cols-4">
          <DiagnosticBlock icon={KeyRound} title="Missing Evidence">
            <TokenList items={missingEvidence} tone="warning" />
          </DiagnosticBlock>
          <DiagnosticBlock icon={AlertTriangle} title="Missing Models">
            <TokenList items={missingModels} tone="danger" />
          </DiagnosticBlock>
          <DiagnosticBlock icon={SearchX} title="Unknown Tokens">
            <TokenList items={unknownTokens} tone="neutral" />
          </DiagnosticBlock>
          <DiagnosticBlock icon={ShieldQuestion} title="Unclassified Examples">
            {unclassified.length > 0 ? (
              <div className="grid gap-2">
                {unclassified.map((item) => (
                  <div key={item.market_id ?? item.title} className="rounded-xl bg-black/20 p-3">
                    <div className="line-clamp-2 text-xs font-medium text-slate-200">{item.title ?? item.market_id}</div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      <Badge tone={statusTone(item.quote_status)}>{item.quote_status ?? "quote unknown"}</Badge>
                      <Badge tone={statusTone(item.domain_signal_status)}>{item.domain_signal_status ?? "model unknown"}</Badge>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyLine />
            )}
          </DiagnosticBlock>
        </div>
      ) : (
        <div className="mt-5 rounded-xl border border-emerald-300/20 bg-emerald-400/10 p-4 text-sm text-emerald-100">
          No classifier or evidence-routing gaps were reported by this scan.
        </div>
      )}

      {hasEntertainmentDiagnostics ? (
        <div className="mt-5 border-t border-white/10 pt-5">
          <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
            <div className="flex items-center gap-2">
              <Film className="h-4 w-4 text-cyan-300" />
              <h3 className="text-sm font-semibold text-white">Entertainment/Culture</h3>
            </div>
            <div className="flex flex-wrap gap-2">
              <Badge tone={payload.entertainment_market_count ? "neutral" : "warning"}>
                markets {payload.entertainment_market_count ?? 0}
              </Badge>
              <Badge tone={payload.entertainment_scored_count ? "success" : "warning"}>
                scored {payload.entertainment_scored_count ?? 0}
              </Badge>
              <Badge tone={payload.entertainment_direct_metric_count ? "success" : "neutral"}>
                direct metrics {payload.entertainment_direct_metric_count ?? 0}
              </Badge>
              <Badge tone={payload.entertainment_context_only_count ? "warning" : "neutral"}>
                context only {payload.entertainment_context_only_count ?? 0}
              </Badge>
            </div>
          </div>
          <div className="mt-4 grid gap-4 xl:grid-cols-3">
            <DiagnosticBlock icon={KeyRound} title="Entertainment Gaps">
              <TokenList items={entertainmentMissing} tone="warning" />
            </DiagnosticBlock>
            <DiagnosticBlock icon={ShieldQuestion} title="Provider Status">
              {entertainmentProviders.length > 0 ? (
                <div className="flex flex-wrap gap-2">
                  {entertainmentProviders.flatMap(([source, statuses]) =>
                    Object.entries(statuses).map(([status, count]) => (
                      <Badge key={`${source}-${status}`} tone={statusTone(status)}>
                        {titleCase(source)} {titleCase(status)}: {count}
                      </Badge>
                    )),
                  )}
                </div>
              ) : (
                <EmptyLine />
              )}
            </DiagnosticBlock>
            <DiagnosticBlock icon={SearchX} title="Examples">
              {entertainmentExamples.length > 0 ? (
                <div className="grid gap-2">
                  {entertainmentExamples.map((item) => (
                    <div key={item.market_id ?? item.ticker ?? item.title} className="rounded-xl bg-black/20 p-3">
                      <div className="line-clamp-2 text-xs font-medium text-slate-200">{item.title ?? item.ticker ?? item.market_id}</div>
                      {"reason" in item && item.reason ? <div className="mt-1 text-xs text-slate-500">{titleCase(item.reason)}</div> : null}
                    </div>
                  ))}
                </div>
              ) : (
                <EmptyLine />
              )}
            </DiagnosticBlock>
          </div>
          {payload.entertainment_discovery_missing_reason ? (
            <p className="mt-3 text-xs text-slate-500">
              Discovery: {titleCase(payload.entertainment_discovery_missing_reason)}
            </p>
          ) : null}
        </div>
      ) : null}
    </Panel>
  );
}

function DiagnosticBlock({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children: ReactNode;
}) {
  return (
    <div className="rounded-xl border border-white/10 bg-white/[0.03] p-4">
      <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
        <Icon className="h-4 w-4 text-cyan-300" />
        {title}
      </div>
      {children}
    </div>
  );
}

function TokenList({
  items,
  tone,
}: {
  items: [string, number][];
  tone: "warning" | "danger" | "neutral";
}) {
  if (items.length === 0) return <EmptyLine />;
  return (
    <div className="flex flex-wrap gap-2">
      {items.map(([name, value]) => (
        <Badge key={name} tone={tone}>
          {titleCase(name)}: {value}
        </Badge>
      ))}
    </div>
  );
}

function EmptyLine() {
  return <p className="text-sm text-slate-500">No rows reported.</p>;
}
