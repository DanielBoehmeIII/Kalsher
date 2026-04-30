"use client";

import { AlertTriangle, KeyRound, SearchX, ShieldQuestion } from "lucide-react";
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
  const hasDiagnostics =
    missingEvidence.length > 0 ||
    missingModels.length > 0 ||
    unknownTokens.length > 0 ||
    unclassified.length > 0;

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
