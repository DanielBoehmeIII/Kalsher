"use client";

import { CircleSlash } from "lucide-react";
import type { ScanPayload } from "@/lib/types";
import { titleCase } from "@/lib/format";
import { Badge, Panel } from "./ui-elements";

export function WhyNoTradesCard({ payload }: { payload: ScanPayload }) {
  const blockers = {
    ...(payload.blocker_counts ?? {}),
    ...(payload.trade_blocker_counts ?? {}),
  };
  const missingEvidence = Object.entries(payload.missing_evidence_counts ?? {}).slice(0, 5);
  const hasTrades = (payload.tradeable_count ?? 0) > 0;

  return (
    <Panel className="p-5">
      <div className="flex items-center gap-3">
        <div className="rounded-xl border border-white/10 bg-white/5 p-2 text-cyan-200">
          <CircleSlash className="h-5 w-5" />
        </div>
        <div>
          <h2 className="text-lg font-semibold text-white">{hasTrades ? "Trade Gate Summary" : "Why No Trades?"}</h2>
          <p className="mt-1 text-sm text-slate-500">{payload.message ?? "Current scan blocker summary"}</p>
        </div>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {Object.entries(blockers).slice(0, 10).map(([name, value]) => (
          <Badge key={name} tone={Number(value) > 0 ? "warning" : "neutral"}>
            {titleCase(name)}: {value}
          </Badge>
        ))}
        {missingEvidence.map(([name, value]) => (
          <Badge key={name} tone="warning">
            {titleCase(name)}: {value}
          </Badge>
        ))}
      </div>
    </Panel>
  );
}
