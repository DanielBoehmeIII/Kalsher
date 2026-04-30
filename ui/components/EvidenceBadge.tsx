"use client";

import { Database, KeyRound } from "lucide-react";
import { formatList } from "@/lib/format";
import { Badge } from "./ui-elements";

export function EvidenceBadge({
  values,
  missing = false,
}: {
  values?: string[];
  missing?: boolean;
}) {
  const count = values?.length ?? 0;
  return (
    <Badge tone={count > 0 ? (missing ? "warning" : "info") : "neutral"} className="normal-case tracking-normal">
      {missing ? <KeyRound className="h-3.5 w-3.5" /> : <Database className="h-3.5 w-3.5" />}
      <span title={formatList(values)}>{count > 0 ? `${count} ${missing ? "missing" : "used"}` : "none"}</span>
    </Badge>
  );
}
