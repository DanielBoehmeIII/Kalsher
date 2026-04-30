"use client";

import type { LucideIcon } from "lucide-react";
import { ArrowUpRight } from "lucide-react";
import { formatCompact } from "@/lib/format";
import { MotionPanel, StatusDot } from "./ui-elements";

export function MetricCard({
  icon: Icon,
  label,
  value,
  helper,
  tone = "info",
}: {
  icon: LucideIcon;
  label: string;
  value: number | undefined;
  helper: string;
  tone?: "success" | "warning" | "danger" | "neutral" | "info";
}) {
  const color =
    tone === "success"
      ? "text-emerald-200 bg-emerald-400/10 border-emerald-300/20"
      : tone === "warning"
        ? "text-amber-200 bg-amber-400/10 border-amber-300/20"
        : tone === "danger"
          ? "text-rose-200 bg-rose-400/10 border-rose-300/20"
          : tone === "neutral"
            ? "text-slate-200 bg-slate-400/10 border-slate-300/20"
            : "text-cyan-200 bg-cyan-400/10 border-cyan-300/20";

  return (
    <MotionPanel className="group p-4">
      <div className="flex items-start justify-between gap-3">
        <div className={`flex h-11 w-11 items-center justify-center rounded-xl border ${color}`}>
          <Icon className="h-5 w-5" />
        </div>
        <ArrowUpRight className="h-4 w-4 text-slate-600 transition group-hover:text-cyan-300" />
      </div>
      <div className="mt-4 flex items-end justify-between gap-3">
        <div>
          <div className="text-3xl font-semibold text-white">{formatCompact(value ?? 0)}</div>
          <div className="mt-1 text-sm font-medium text-slate-300">{label}</div>
        </div>
        <StatusDot tone={tone} />
      </div>
      <p className="mt-3 text-xs leading-5 text-slate-500">{helper}</p>
    </MotionPanel>
  );
}
