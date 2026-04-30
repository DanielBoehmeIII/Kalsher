"use client";

import { AlertCircle, CheckCircle2 } from "lucide-react";
import { Badge } from "./ui-elements";

export function ReasonBadge({ value }: { value?: string | null }) {
  const hasReason = Boolean(value && value !== "-");
  return (
    <Badge tone={hasReason ? "warning" : "success"} className="normal-case tracking-normal">
      {hasReason ? <AlertCircle className="h-3.5 w-3.5" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
      {hasReason ? value : "clear"}
    </Badge>
  );
}
