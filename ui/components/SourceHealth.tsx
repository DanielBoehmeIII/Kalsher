"use client";

import { ChevronDown, ChevronRight, CloudLightning, Coins, Database, LineChart } from "lucide-react";
import { useState } from "react";
import { Badge, Panel, StatusDot, statusTone } from "./ui-elements";

const sourceIcons = {
  kalshi: Database,
  macro: LineChart,
  crypto: Coins,
  snapshots: CloudLightning,
};

export function SourceHealth({
  statuses,
  errors,
}: {
  statuses: Record<string, string>;
  errors?: Record<string, string | null>;
}) {
  return (
    <Panel className="p-5">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-white">Data Source Health</h2>
          <p className="mt-1 text-sm text-slate-500">Live adapters and stateful market inputs</p>
        </div>
        <Badge tone="info">routing online</Badge>
      </div>
      <div className="mt-5 grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {["kalshi", "macro", "crypto", "snapshots"].map((source) => (
          <SourceTile key={source} source={source} status={statuses[source]} error={errors?.[source]} />
        ))}
      </div>
    </Panel>
  );
}

function SourceTile({ source, status, error }: { source: string; status?: string; error?: string | null }) {
  const [open, setOpen] = useState(false);
  const Icon = sourceIcons[source as keyof typeof sourceIcons] ?? Database;
  const tone = statusTone(status);
  const isDisabled = (status ?? "").toLowerCase().startsWith("disabled");
  return (
    <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-white/10 bg-white/5 text-slate-200">
            <Icon className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-semibold capitalize text-white">{source}</div>
            <div className="mt-1 flex items-center gap-2 text-xs text-slate-500">
              <StatusDot tone={tone} />
              {isDisabled ? "UNAVAILABLE" : (status ?? "unknown").toUpperCase()}
            </div>
          </div>
        </div>
        <Badge tone={tone}>{isDisabled ? "DISABLED" : tone === "success" ? "LIVE" : tone === "danger" ? "FAIL" : "INACTIVE"}</Badge>
      </div>
      {isDisabled ? (
        <p className="mt-3 text-xs leading-5 text-slate-400">Snapshot history disabled in serverless runtime.</p>
      ) : error ? (
        <>
          <button
            type="button"
            onClick={() => setOpen((value) => !value)}
            className="mt-3 flex w-full items-center gap-2 text-left text-xs text-amber-200"
          >
            {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            Error details
          </button>
          {open && error ? <p className="mt-2 rounded-xl bg-black/30 p-3 text-xs leading-5 text-slate-300">{error}</p> : null}
        </>
      ) : null}
    </div>
  );
}
