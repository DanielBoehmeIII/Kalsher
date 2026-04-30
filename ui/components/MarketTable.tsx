"use client";

import {
  type ColumnDef,
  type ColumnFiltersState,
  type ExpandedState,
  type SortingState,
  type VisibilityState,
  flexRender,
  getCoreRowModel,
  getExpandedRowModel,
  getFilteredRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
} from "@tanstack/react-table";
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp, Columns3, Copy, Search } from "lucide-react";
import { Fragment } from "react";
import { useMemo, useState } from "react";
import type { ScanMarket } from "@/lib/types";
import { formatList, formatPercent, formatSignedPercent, titleCase } from "@/lib/format";
import { EvidenceBadge } from "./EvidenceBadge";
import { ExpandedMarketRow } from "./ExpandedMarketRow";
import { ReasonBadge } from "./ReasonBadge";
import { SignalBadge, StatusBadge } from "./StatusBadge";
import { Badge, Panel, cn } from "./ui-elements";

type FilterKey = "domain" | "signal" | "tradeable" | "quote_status" | "domain_signal_status" | "rankable_quote";

export function MarketTable({ markets, diagnostics = false }: { markets: ScanMarket[]; diagnostics?: boolean }) {
  const [globalFilter, setGlobalFilter] = useState("");
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>([]);
  const [sorting, setSorting] = useState<SortingState>([{ id: "edge", desc: true }]);
  const [expanded, setExpanded] = useState<ExpandedState>({});
  const [columnVisibility, setColumnVisibility] = useState<VisibilityState>({
    missing_evidence_sources: diagnostics,
    quote_status: diagnostics,
  });
  const [copied, setCopied] = useState<string | null>(null);

  const columns = useMemo<ColumnDef<ScanMarket>[]>(
    () => [
      {
        id: "market",
        accessorFn: (row) => `${row.title ?? ""} ${row.market_id ?? ""} ${row.stable_id ?? ""}`,
        header: "Market",
        size: 420,
        cell: ({ row }) => {
          const item = row.original;
          return (
            <div className="flex min-w-[360px] items-start gap-3">
              <button
                type="button"
                onClick={row.getToggleExpandedHandler()}
                className="mt-1 rounded-lg border border-white/10 bg-white/5 p-1 text-slate-400 hover:text-cyan-200"
              >
                {row.getIsExpanded() ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
              </button>
              <div className="min-w-0">
                <div className="line-clamp-2 font-medium text-slate-100">{item.title ?? item.market_id}</div>
                <button
                  type="button"
                  onClick={() => copyMarketId(item.market_id)}
                  className="mt-1 inline-flex max-w-[320px] items-center gap-1 truncate font-mono text-[11px] text-slate-500 hover:text-cyan-300"
                >
                  <Copy className="h-3 w-3 shrink-0" />
                  {copied === item.market_id ? "copied" : item.market_id ?? item.stable_id ?? "-"}
                </button>
              </div>
            </div>
          );
        },
      },
      {
        accessorKey: "domain",
        header: "Domain",
        cell: ({ getValue }) => <Badge tone="purple">{titleCase(getValue<string>())}</Badge>,
        filterFn: "equalsString",
      },
      {
        accessorKey: "domain_model_name",
        header: "Domain Model",
        cell: ({ row }) => (
          <div className="min-w-[150px]">
            <div className="text-xs text-slate-300">{row.original.domain_model_name ?? "-"}</div>
            <div className="mt-1"><StatusBadge value={row.original.domain_signal_status} /></div>
          </div>
        ),
      },
      numericColumn("p_market", "p_market", false),
      numericColumn("p_model", "p_model", false),
      numericColumn("edge", "Edge", true),
      numericColumn("required_edge", "Required", false),
      {
        accessorKey: "signal",
        header: "Signal",
        cell: ({ getValue }) => <SignalBadge value={getValue<string>()} />,
        filterFn: "equalsString",
      },
      {
        accessorKey: "tradeable",
        header: "Trade",
        cell: ({ getValue }) => <Badge tone={getValue<boolean>() ? "success" : "neutral"}>{getValue<boolean>() ? "yes" : "no"}</Badge>,
        filterFn: booleanFilter,
      },
      {
        accessorKey: "quote_status",
        header: "Quote",
        cell: ({ getValue }) => <StatusBadge value={getValue<string>()} />,
        filterFn: "equalsString",
      },
      {
        accessorKey: "rankable_quote",
        header: "Rankable",
        cell: ({ getValue }) => <Badge tone={getValue<boolean>() ? "success" : "neutral"}>{getValue<boolean>() ? "yes" : "no"}</Badge>,
        filterFn: booleanFilter,
      },
      {
        accessorKey: "evidence_sources_used",
        header: "Evidence Used",
        cell: ({ getValue }) => <EvidenceBadge values={getValue<string[]>()} />,
        enableSorting: false,
      },
      {
        accessorKey: "missing_evidence_sources",
        header: "Missing Evidence",
        cell: ({ getValue }) => <EvidenceBadge values={getValue<string[]>()} missing />,
        enableSorting: false,
      },
      {
        accessorKey: "reason",
        header: "Reason",
        cell: ({ row }) => (
          <div className="max-w-[360px]">
            <p className="line-clamp-2 text-xs leading-5 text-slate-400" title={row.original.reason ?? row.original.domain_explanation ?? ""}>
              {row.original.reason ?? row.original.domain_explanation ?? "-"}
            </p>
          </div>
        ),
        filterFn: "includesString",
      },
    ],
    [copied],
  );

  const table = useReactTable({
    data: markets,
    columns,
    state: { globalFilter, columnFilters, sorting, expanded, columnVisibility },
    getRowCanExpand: () => true,
    onGlobalFilterChange: setGlobalFilter,
    onColumnFiltersChange: setColumnFilters,
    onSortingChange: setSorting,
    onExpandedChange: setExpanded,
    onColumnVisibilityChange: setColumnVisibility,
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getExpandedRowModel: getExpandedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
    initialState: { pagination: { pageSize: 25 } },
  });

  const optionValues = useMemo(() => {
    const values = (key: keyof ScanMarket) => Array.from(new Set(markets.map((item) => String(item[key] ?? "")).filter(Boolean))).sort();
    return {
      domain: values("domain"),
      signal: values("signal"),
      quote_status: values("quote_status"),
      domain_signal_status: values("domain_signal_status"),
    };
  }, [markets]);

  async function copyMarketId(id?: string) {
    if (!id) return;
    await navigator.clipboard?.writeText(id);
    setCopied(id);
    window.setTimeout(() => setCopied(null), 1200);
  }

  return (
    <Panel className="overflow-hidden">
      <div className="border-b border-white/10 p-5">
        <div className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
          <div>
            <h2 className="text-lg font-semibold text-white">{diagnostics ? "Diagnostics Market Table" : "Markets"}</h2>
            <p className="mt-1 text-sm text-slate-500">
              {table.getFilteredRowModel().rows.length} of {markets.length} rows visible
            </p>
          </div>
          <div className="relative w-full xl:max-w-md">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              value={globalFilter}
              onChange={(event) => setGlobalFilter(event.target.value)}
              placeholder="Search market, id, reason..."
              className="w-full rounded-xl border border-white/10 bg-black/30 py-2 pl-9 pr-3 text-sm text-slate-100 outline-none ring-cyan-400/30 transition placeholder:text-slate-600 focus:border-cyan-300/40 focus:ring-4"
            />
          </div>
        </div>

        <div className="mt-4 grid gap-2 md:grid-cols-3 xl:grid-cols-7">
          <ColumnSelect table={table} columnId="domain" label="Domain" values={optionValues.domain} />
          <ColumnSelect table={table} columnId="signal" label="Signal" values={optionValues.signal} />
          <BooleanSelect table={table} columnId="tradeable" label="Tradeable" />
          <BooleanSelect table={table} columnId="rankable_quote" label="Rankable" />
          <ColumnSelect table={table} columnId="quote_status" label="Quote" values={optionValues.quote_status} />
          <ColumnSelect table={table} columnId="domain_signal_status" label="Model" values={optionValues.domain_signal_status} />
          <ColumnSelect table={table} columnId="reason" label="Reason" values={["insufficient", "threshold", "spread", "missing", "ok"]} freeText />
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-2 text-xs text-slate-500">
            <Columns3 className="h-3.5 w-3.5" />
            Columns
          </div>
          {table.getAllLeafColumns().filter((column) => column.getCanHide()).map((column) => (
            <label key={column.id} className="inline-flex items-center gap-1 rounded-full border border-white/10 bg-white/[0.03] px-2 py-1 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={column.getIsVisible()}
                onChange={column.getToggleVisibilityHandler()}
                className="accent-cyan-300"
              />
              {titleCase(column.id)}
            </label>
          ))}
        </div>
      </div>

      <div className="max-h-[720px] overflow-auto">
        <table className="min-w-full border-collapse text-left text-sm">
          <thead className="sticky top-0 z-10 bg-slate-950/95 text-xs uppercase text-slate-500 backdrop-blur">
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id}>
                {headerGroup.headers.map((header) => (
                  <th key={header.id} className="border-b border-white/10 px-4 py-3 font-semibold">
                    <button
                      type="button"
                      disabled={!header.column.getCanSort()}
                      onClick={header.column.getToggleSortingHandler()}
                      className={cn("inline-flex items-center gap-1", header.column.getCanSort() && "hover:text-cyan-200")}
                    >
                      {flexRender(header.column.columnDef.header, header.getContext())}
                      {header.column.getIsSorted() === "asc" ? "↑" : header.column.getIsSorted() === "desc" ? "↓" : ""}
                    </button>
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <Fragment key={row.id}>
                <tr className="border-b border-white/5 align-top transition hover:bg-white/[0.035]">
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="px-4 py-4">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
                {row.getIsExpanded() ? (
                  <tr key={`${row.id}-expanded`} className="border-b border-white/5">
                    <td colSpan={row.getVisibleCells().length} className="px-4 pb-4">
                      <ExpandedMarketRow item={row.original} />
                    </td>
                  </tr>
                ) : null}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {table.getFilteredRowModel().rows.length === 0 ? (
        <div className="border-t border-white/10 p-8 text-center text-sm text-slate-500">
          No markets match the active filters.
        </div>
      ) : null}
      <div className="flex flex-col gap-3 border-t border-white/10 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="text-xs text-slate-500">
          Page {table.getState().pagination.pageIndex + 1} of {table.getPageCount() || 1}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => table.previousPage()}
            disabled={!table.getCanPreviousPage()}
            className="inline-flex items-center gap-1 rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2 text-sm text-slate-300 disabled:opacity-40"
          >
            <ChevronLeft className="h-4 w-4" />
            Prev
          </button>
          <button
            type="button"
            onClick={() => table.nextPage()}
            disabled={!table.getCanNextPage()}
            className="inline-flex items-center gap-1 rounded-xl border border-white/10 bg-white/[0.03] px-3 py-2 text-sm text-slate-300 disabled:opacity-40"
          >
            Next
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>
    </Panel>
  );
}

function numericColumn(accessorKey: keyof ScanMarket, header: string, signed: boolean): ColumnDef<ScanMarket> {
  return {
    accessorKey,
    header,
    cell: ({ getValue }) => {
      const value = getValue<number | null | undefined>();
      return (
        <span className={cn("tabular-nums", signed && (Number(value ?? 0) > 0 ? "text-emerald-300" : Number(value ?? 0) < 0 ? "text-rose-300" : "text-slate-400"))}>
          {signed ? formatSignedPercent(value) : formatPercent(value)}
        </span>
      );
    },
    sortingFn: "basic",
  };
}

function booleanFilter(row: { getValue: (columnId: string) => unknown }, columnId: string, filterValue: unknown) {
  if (filterValue === "all" || filterValue == null || filterValue === "") return true;
  return String(Boolean(row.getValue(columnId))) === String(filterValue);
}

function ColumnSelect({
  table,
  columnId,
  label,
  values,
  freeText = false,
}: {
  table: ReturnType<typeof useReactTable<ScanMarket>>;
  columnId: FilterKey | "reason";
  label: string;
  values: string[];
  freeText?: boolean;
}) {
  const column = table.getColumn(columnId);
  const current = String(column?.getFilterValue() ?? "all");
  return (
    <label className="text-[11px] uppercase text-slate-500">
      {label}
      <select
        value={current}
        onChange={(event) => column?.setFilterValue(event.target.value === "all" ? undefined : event.target.value)}
        className="mt-1 w-full rounded-xl border border-white/10 bg-slate-950 px-2 py-2 text-sm normal-case text-slate-200 outline-none"
      >
        <option value="all">All</option>
        {values.map((item) => (
          <option key={item} value={item}>{freeText ? item : titleCase(item)}</option>
        ))}
      </select>
    </label>
  );
}

function BooleanSelect({
  table,
  columnId,
  label,
}: {
  table: ReturnType<typeof useReactTable<ScanMarket>>;
  columnId: "tradeable" | "rankable_quote";
  label: string;
}) {
  return (
    <ColumnSelect table={table} columnId={columnId} label={label} values={["true", "false"]} />
  );
}
