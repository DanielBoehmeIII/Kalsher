"use client";

import { Badge, signalTone, statusTone } from "./ui-elements";

export function StatusBadge({ value }: { value?: string | null }) {
  return <Badge tone={statusTone(value ?? undefined)}>{value ?? "-"}</Badge>;
}

export function SignalBadge({ value }: { value?: string | null }) {
  return <Badge tone={signalTone(value ?? undefined)}>{value ?? "-"}</Badge>;
}
