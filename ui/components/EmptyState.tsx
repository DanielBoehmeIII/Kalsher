"use client";

import { CircleSlash, ShieldAlert } from "lucide-react";
import { Badge, Panel } from "./ui-elements";

export function EmptyState({
  title,
  description,
  blockers,
}: {
  title: string;
  description: string;
  blockers?: [string, number][];
}) {
  return (
    <Panel className="relative overflow-hidden p-8 text-center">
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_center,rgba(14,165,233,0.16),transparent_40%)]" />
      <div className="relative mx-auto flex h-14 w-14 items-center justify-center rounded-2xl border border-cyan-300/20 bg-cyan-300/10 text-cyan-100">
        <CircleSlash className="h-7 w-7" />
      </div>
      <h3 className="relative mt-4 text-xl font-semibold text-white">{title}</h3>
      <p className="relative mx-auto mt-2 max-w-2xl text-sm leading-6 text-slate-400">{description}</p>
      {blockers && blockers.length > 0 ? (
        <div className="relative mt-5 flex flex-wrap justify-center gap-2">
          {blockers.slice(0, 6).map(([name, value]) => (
            <Badge key={name} tone="warning">
              <ShieldAlert className="h-3.5 w-3.5" />
              {name}: {value}
            </Badge>
          ))}
        </div>
      ) : null}
    </Panel>
  );
}
