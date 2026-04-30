"use client";

import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { titleCase } from "@/lib/format";
import { Panel } from "./ui-elements";

const colors = ["#f59e0b", "#fb7185", "#22d3ee", "#a78bfa", "#34d399", "#60a5fa"];

export function MissingEvidenceChart({ counts }: { counts?: Record<string, number> }) {
  const data = Object.entries(counts ?? {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, 8)
    .map(([name, value]) => ({ name, value }));

  return (
    <Panel className="p-5">
      <h2 className="text-lg font-semibold text-white">Missing Evidence</h2>
      <p className="mt-1 text-sm text-slate-500">Most common provider gaps blocking richer domain models</p>
      {data.length > 0 ? (
        <div className="mt-4 h-72">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} layout="vertical" margin={{ left: 18, right: 8, top: 8, bottom: 8 }}>
              <CartesianGrid stroke="rgba(148,163,184,0.14)" horizontal={false} />
              <XAxis type="number" tick={{ fill: "#94a3b8", fontSize: 11 }} />
              <YAxis type="category" width={130} dataKey="name" tick={{ fill: "#94a3b8", fontSize: 11 }} tickFormatter={titleCase} />
              <Tooltip
                contentStyle={{ background: "#020617", border: "1px solid rgba(255,255,255,0.12)", borderRadius: 12, color: "#e2e8f0" }}
                formatter={(value, name) => [value, titleCase(String(name))]}
              />
              <Bar dataKey="value" radius={[0, 8, 8, 0]}>
                {data.map((entry, index) => (
                  <Cell key={entry.name} fill={colors[index % colors.length]} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <div className="mt-4 flex h-72 items-center justify-center rounded-xl border border-dashed border-white/10 bg-white/[0.02] text-sm text-slate-500">
          No missing evidence counts reported.
        </div>
      )}
    </Panel>
  );
}
