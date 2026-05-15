"use client";

import { AlertTriangle } from "lucide-react";
import { Panel } from "./ui-elements";

export function ErrorState({ error }: { error: string }) {
  return (
    <Panel className="border-rose-400/25 bg-rose-950/30 p-6">
      <div className="flex items-start gap-4">
        <div className="rounded-2xl border border-rose-300/20 bg-rose-400/10 p-3 text-rose-200">
          <AlertTriangle className="h-6 w-6" />
        </div>
        <div>
          <h2 className="text-lg font-semibold text-white">Backend connection error</h2>
          <p className="mt-1 text-sm text-rose-100/80">{error}</p>
          <p className="mt-2 text-sm text-slate-400">Set `NEXT_PUBLIC_KALSHER_API_URL` or start the backend, then refresh.</p>
        </div>
      </div>
    </Panel>
  );
}
