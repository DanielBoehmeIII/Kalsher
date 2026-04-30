"use client";

import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ScanPayload } from "@/lib/types";
import { Panel } from "./ui-elements";

const colors = ["#22d3ee", "#34d399", "#f59e0b", "#a78bfa"];

export function AdjustmentSourceChart({ payload }: { payload: ScanPayload }) {
  const data = [
    { name: "Domain", value: payload.markets_with_domain_adj ?? 0 },
    { name: "Snapshot", value: payload.markets_with_snapshot_adj ?? 0 },
    { name: "Microstructure", value: payload.markets_with_microstructure_adj ?? 0 },
    { name: "Any", value: payload.markets_with_any_adjustment ?? 0 },
  ];
  return (
    <Panel className="p-5">
      <h2 className="text-lg font-semibold text-white">Adjustment Sources</h2>
      <p className="mt-1 text-sm text-slate-500">Where non-zero model adjustments came from</p>
      <div className="mt-4 h-72">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ left: -18, right: 8, top: 8, bottom: 10 }}>
            <CartesianGrid stroke="rgba(148,163,184,0.14)" vertical={false} />
            <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 11 }} />
            <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} />
            <Tooltip contentStyle={{ background: "#020617", border: "1px solid rgba(255,255,255,0.12)", borderRadius: 12, color: "#e2e8f0" }} />
            <Bar dataKey="value" radius={[8, 8, 0, 0]}>
              {data.map((entry, index) => (
                <Cell key={entry.name} fill={colors[index % colors.length]} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </Panel>
  );
}
