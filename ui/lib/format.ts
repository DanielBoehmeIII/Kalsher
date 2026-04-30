export function formatNumber(value: number | null | undefined, digits = 2) {
  if (value == null || Number.isNaN(value)) return "-";
  return value.toLocaleString(undefined, {
    maximumFractionDigits: digits,
    minimumFractionDigits: digits,
  });
}

export function formatCompact(value: number | null | undefined) {
  if (value == null || Number.isNaN(value)) return "-";
  return Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

export function formatPercent(value: number | null | undefined, digits = 2) {
  if (value == null || Number.isNaN(value)) return "-";
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatSignedPercent(value: number | null | undefined, digits = 2) {
  if (value == null || Number.isNaN(value)) return "-";
  const sign = value > 0 ? "+" : "";
  return `${sign}${(value * 100).toFixed(digits)}%`;
}

export function formatList(value: string[] | undefined, empty = "-") {
  return value && value.length > 0 ? value.join(", ") : empty;
}

export function titleCase(value: string | undefined) {
  if (!value) return "-";
  return value
    .replace(/[/_-]+/g, " ")
    .split(" ")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function timeLabel(value: Date | null) {
  if (!value) return "Never";
  return `${formatDistanceToNowStrict(value, { addSuffix: true })} (${formatDate(value, "HH:mm:ss")})`;
}
import { formatDistanceToNowStrict, format as formatDate } from "date-fns";
