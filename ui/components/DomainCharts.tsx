"use client";

import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Panel } from "./ui-elements";
import { titleCase } from "@/lib/format";

const palette = ["#22d3ee", "#34d399", "#a78bfa", "#f59e0b", "#fb7185", "#60a5fa", "#f472b6", "#94a3b8"];

export function DomainCharts({
  domainCounts,
  statusCounts,
}: {
  domainCounts?: Record<string, number>;
  statusCounts?: Record<string, number>;
}) {
  const domainData = Object.entries(domainCounts ?? {}).map(([name, value]) => ({ name, value }));
  const statusData = Object.entries(statusCounts ?? {}).map(([name, value]) => ({ name, value }));
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Panel className="p-5">
        <h2 className="text-lg font-semibold text-white">Domain Distribution</h2>
        <p className="mt-1 text-sm text-slate-500">Current scan by classified market domain</p>
        {domainData.length > 0 ? (
          <>
            <div className="mt-4 h-72">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={domainData} dataKey="value" nameKey="name" innerRadius={62} outerRadius={104} paddingAngle={4}>
                    {domainData.map((entry, index) => (
                      <Cell key={entry.name} fill={palette[index % palette.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{ background: "#020617", border: "1px solid rgba(255,255,255,0.12)", borderRadius: 12, color: "#e2e8f0" }}
                    formatter={(value, name) => [value, titleCase(String(name))]}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <div className="flex flex-wrap gap-2">
              {domainData.map((item, index) => (
                <span key={item.name} className="inline-flex items-center gap-2 rounded-full bg-white/5 px-2.5 py-1 text-xs text-slate-300">
                  <span className="h-2 w-2 rounded-full" style={{ background: palette[index % palette.length] }} />
                  {titleCase(item.name)} {item.value}
                </span>
              ))}
            </div>
          </>
        ) : (
          <EmptyChart label="No domain counts reported." />
        )}
      </Panel>

      <Panel className="p-5">
        <h2 className="text-lg font-semibold text-white">Model Status Mix</h2>
        <p className="mt-1 text-sm text-slate-500">How domain models resolved scanned rows</p>
        {statusData.length > 0 ? (
          <div className="mt-4 h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={statusData} margin={{ left: -18, right: 8, top: 8, bottom: 10 }}>
                <CartesianGrid stroke="rgba(148,163,184,0.14)" vertical={false} />
                <XAxis dataKey="name" tick={{ fill: "#94a3b8", fontSize: 11 }} tickFormatter={titleCase} interval={0} angle={-12} textAnchor="end" height={52} />
                <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} />
                <Tooltip
                  contentStyle={{ background: "#020617", border: "1px solid rgba(255,255,255,0.12)", borderRadius: 12, color: "#e2e8f0" }}
                  formatter={(value, name) => [value, titleCase(String(name))]}
                />
                <Bar dataKey="value" radius={[8, 8, 0, 0]}>
                  {statusData.map((entry, index) => (
                    <Cell key={entry.name} fill={palette[(index + 2) % palette.length]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <EmptyChart label="No model status counts reported." />
        )}
      </Panel>
    </div>
  );
}

function EmptyChart({ label }: { label: string }) {
  return (
    <div className="mt-4 flex h-72 items-center justify-center rounded-xl border border-dashed border-white/10 bg-white/[0.02] text-sm text-slate-500">
      {label}
    </div>
  );
}
