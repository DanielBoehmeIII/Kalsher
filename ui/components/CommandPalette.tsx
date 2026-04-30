"use client";

import { Command } from "cmdk";
import { Search } from "lucide-react";
import type { ScanPayload } from "@/lib/types";

export function CommandPalette({
  open,
  onOpenChange,
  payload,
  onRefresh,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  payload: ScanPayload | null;
  onRefresh: () => void;
}) {
  if (!open) return null;
  const markets = (payload?.markets ?? []).slice(0, 20);
  return (
    <div className="fixed inset-0 z-50 bg-black/60 p-4 backdrop-blur-sm" onClick={() => onOpenChange(false)}>
      <Command
        className="mx-auto mt-20 max-w-2xl overflow-hidden rounded-2xl border border-white/10 bg-slate-950 shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center gap-2 border-b border-white/10 px-4">
          <Search className="h-4 w-4 text-slate-500" />
          <Command.Input className="h-12 w-full bg-transparent text-sm text-slate-100 outline-none placeholder:text-slate-600" placeholder="Search commands or markets..." />
        </div>
        <Command.List className="max-h-[420px] overflow-auto p-2">
          <Command.Empty className="p-4 text-sm text-slate-500">No result.</Command.Empty>
          <Command.Group heading="Actions" className="text-xs text-slate-500">
            <Command.Item
              className="cursor-pointer rounded-xl px-3 py-2 text-sm text-slate-200 aria-selected:bg-white/10"
              onSelect={() => {
                onRefresh();
                onOpenChange(false);
              }}
            >
              Refresh scan
            </Command.Item>
          </Command.Group>
          <Command.Group heading="Markets" className="text-xs text-slate-500">
            {markets.map((market) => (
              <Command.Item
                key={market.market_id ?? market.stable_id}
                value={`${market.title ?? ""} ${market.market_id ?? ""}`}
                className="cursor-pointer rounded-xl px-3 py-2 text-sm text-slate-200 aria-selected:bg-white/10"
                onSelect={() => {
                  if (market.market_id) navigator.clipboard?.writeText(market.market_id);
                  onOpenChange(false);
                }}
              >
                <div className="line-clamp-1">{market.title ?? market.market_id}</div>
                <div className="font-mono text-[11px] text-slate-500">{market.market_id}</div>
              </Command.Item>
            ))}
          </Command.Group>
        </Command.List>
      </Command>
    </div>
  );
}
