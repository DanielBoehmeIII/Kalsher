"use client";

import clsx from "clsx";
import { motion } from "framer-motion";
import type { ReactNode } from "react";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: Parameters<typeof clsx>) {
  return twMerge(clsx(...inputs));
}

export function Panel({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-white/10 bg-slate-950/55 shadow-2xl shadow-black/20 backdrop-blur-xl",
        className,
      )}
    >
      {children}
    </div>
  );
}

export function MotionPanel({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <motion.div
      whileHover={{ y: -3, scale: 1.01 }}
      transition={{ duration: 0.18, ease: "easeOut" }}
      className={cn(
        "rounded-2xl border border-white/10 bg-slate-950/55 shadow-2xl shadow-black/20 backdrop-blur-xl",
        className,
      )}
    >
      {children}
    </motion.div>
  );
}

export function StatusDot({ tone = "neutral" }: { tone?: "success" | "warning" | "danger" | "neutral" | "info" }) {
  return (
    <span
      className={cn(
        "inline-flex h-2.5 w-2.5 rounded-full shadow-[0_0_18px_currentColor]",
        tone === "success" && "bg-emerald-400 text-emerald-400",
        tone === "warning" && "bg-amber-400 text-amber-400",
        tone === "danger" && "bg-rose-400 text-rose-400",
        tone === "info" && "bg-cyan-400 text-cyan-400",
        tone === "neutral" && "bg-slate-500 text-slate-500",
      )}
    />
  );
}

export function Badge({
  children,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  tone?: "success" | "warning" | "danger" | "neutral" | "info" | "purple";
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-1 text-[11px] font-semibold uppercase tracking-wide",
        tone === "success" && "border-emerald-400/30 bg-emerald-400/10 text-emerald-200",
        tone === "warning" && "border-amber-400/30 bg-amber-400/10 text-amber-200",
        tone === "danger" && "border-rose-400/30 bg-rose-400/10 text-rose-200",
        tone === "info" && "border-cyan-400/30 bg-cyan-400/10 text-cyan-200",
        tone === "purple" && "border-violet-400/30 bg-violet-400/10 text-violet-200",
        tone === "neutral" && "border-slate-500/30 bg-slate-500/10 text-slate-300",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-xl bg-white/10", className)} />;
}

export function statusTone(value?: string): "success" | "warning" | "danger" | "neutral" | "info" {
  const normalized = (value ?? "").toLowerCase();
  if (["live", "fred", "coingecko", "active", "ok", "usable"].includes(normalized)) return "success";
  if (["seeded", "no_adjustment", "inactive", "missing_key", "not_implemented"].includes(normalized)) return "warning";
  if (["source_failed", "fail", "failed", "error", "insufficient_data", "model_missing"].includes(normalized)) return "danger";
  if (["not_evaluated", "unknown"].includes(normalized)) return "neutral";
  if (normalized.startsWith("disabled")) return "warning";
  if (normalized.includes("fail")) return "danger";
  return "info";
}

export function signalTone(value?: string): "success" | "warning" | "danger" | "neutral" | "info" {
  if (value === "BUY_YES") return "success";
  if (value === "BUY_NO") return "danger";
  if (value === "HOLD") return "warning";
  return "neutral";
}
