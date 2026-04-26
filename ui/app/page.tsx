type ScanMarket = {
  market_id?: string;
  title?: string;
  market_type?: string;
  asset_class?: string;
  status?: string;
  reason?: string;
  yes_bid?: number | null;
  yes_ask?: number | null;
  volume?: number | null;
  p_market?: number | null;
  p_model?: number | null;
  edge?: number | null;
  signal?: string;
  tradeable?: boolean;
  signal_adjustment?: number | null;
  signal_inputs?: {
    inflation_trend?: number | null;
    rate_trend?: number | null;
    momentum?: number | null;
    volatility?: number | null;
    deviation?: number | null;
    deviation_speed?: number | null;
    rolling_std?: number | null;
    dislocation_signal?: number | null;
    regime_classification?: string | null;
  };
  data_sources?: Record<string, string>;
  confidence?: number | null;
};

type ScanPayload = {
  count?: number;
  markets?: ScanMarket[];
  data_source_status?: Record<string, string>;
};

const API_URL = process.env.KALSHER_API_URL ?? "http://127.0.0.1:8000";

async function fetchScanPayload(): Promise<
  | { ok: true; payload: ScanPayload }
  | { ok: false; error: string }
> {
  try {
    const response = await fetch(`${API_URL}/scan`, { cache: "no-store" });
    if (!response.ok) {
      const detail = await response.text();
      return {
        ok: false,
        error: `Scan failed: ${response.status} ${response.statusText}${detail ? ` - ${detail}` : ""}`,
      };
    }
    return { ok: true, payload: await response.json() };
  } catch (error) {
    return {
      ok: false,
      error: error instanceof Error ? error.message : "Scan failed",
    };
  }
}

function formatNumber(value: number | null | undefined, digits = 3) {
  return value == null ? "-" : value.toFixed(digits);
}

function formatPercent(value: number | null | undefined) {
  return value == null ? "-" : `${(value * 100).toFixed(2)}%`;
}

function signalClasses(signal: string | undefined, status: string | undefined) {
  if (signal === "BUY_YES") {
    return "bg-green-50 text-green-800";
  }
  if (signal === "BUY_NO") {
    return "bg-red-50 text-red-800";
  }
  if (status !== "ok") {
    return "bg-gray-100 text-gray-700";
  }
  return "bg-white text-gray-900";
}

function sourceState(value: string | undefined) {
  const upper = (value ?? "fail").toUpperCase();
  const state = ["LIVE", "FRED", "COINGECKO"].includes(upper) ? "LIVE" : "FAIL";
  return { upper, state };
}

function sourceClasses(state: string) {
  return state === "LIVE"
    ? "border-green-200 bg-green-50 text-green-900"
    : "border-red-200 bg-red-50 text-red-900";
}

export default async function Home() {
  const scan = await fetchScanPayload();

  if (scan.ok === false) {
    return (
      <main className="min-h-screen bg-gray-50 px-6 py-10 font-sans text-gray-950">
        <div className="mx-auto max-w-6xl space-y-4">
          <h1 className="text-4xl font-bold">Kalsher Market Scanner</h1>
          <p className="text-gray-600">
            Live Kalshi scan using real Kalshi, FRED, and CoinGecko inputs only.
          </p>
          <section className="border border-red-200 bg-red-50 p-4 text-red-800">
            {scan.error}
          </section>
        </div>
      </main>
    );
  }

  const payload = scan.payload;
  const results = payload.markets ?? [];
  const statuses = payload.data_source_status ?? {};
  const liveModels = results.filter((item) => item.status === "ok").length;
  const insufficient = results.filter((item) => item.status !== "ok").length;
  const tradeable = results.filter((item) => Boolean(item.tradeable)).length;
  const topOpportunities = [...results]
    .filter((item) => item.status === "ok" && item.edge != null)
    .sort(
      (a, b) =>
        Number(Boolean(b.tradeable)) - Number(Boolean(a.tradeable)) ||
        Math.abs(b.edge ?? 0) - Math.abs(a.edge ?? 0),
    )
    .slice(0, 5);
  const ranked = results.filter(
    (item) => item.status === "ok" && item.edge != null,
  );

  return (
    <main className="min-h-screen bg-gray-50 px-6 py-10 font-sans text-gray-950">
      <div className="mx-auto max-w-7xl space-y-8">
        <header className="space-y-2">
          <h1 className="text-4xl font-bold">Kalsher Market Scanner</h1>
          <p className="text-gray-600">
            Live Kalshi scan using real Kalshi, FRED, and CoinGecko inputs only.
          </p>
        </header>

        <section className="space-y-3">
          <h2 className="text-xl font-semibold">Data Source Status</h2>
          <div className="grid gap-3 md:grid-cols-3">
            {["kalshi", "macro", "crypto", "snapshots"].map((source) => {
              const state = sourceState(statuses[source]);
              return (
                <div key={source} className={`border p-4 ${sourceClasses(state.state)}`}>
                  <div className="text-sm font-medium capitalize text-gray-600">
                    {source}
                  </div>
                  <div className="mt-2 text-2xl font-semibold">{state.state}</div>
                  <div className="text-sm text-gray-500">{state.upper}</div>
                </div>
              );
            })}
          </div>
        </section>

        <section className="grid gap-3 md:grid-cols-4">
          <div className="border border-gray-200 bg-white p-4">
            <div className="text-sm text-gray-600">Markets</div>
            <div className="mt-2 text-2xl font-semibold">{results.length}</div>
          </div>
          <div className="border border-gray-200 bg-white p-4">
            <div className="text-sm text-gray-600">Live Models</div>
            <div className="mt-2 text-2xl font-semibold">{liveModels}</div>
          </div>
          <div className="border border-gray-200 bg-white p-4">
            <div className="text-sm text-gray-600">Insufficient Data</div>
            <div className="mt-2 text-2xl font-semibold">{insufficient}</div>
          </div>
          <div className="border border-gray-200 bg-white p-4">
            <div className="text-sm text-gray-600">Tradeable</div>
            <div className="mt-2 text-2xl font-semibold">{tradeable}</div>
          </div>
        </section>

        <section className="space-y-3">
          <h2 className="text-xl font-semibold">Top Opportunities</h2>
          {topOpportunities.length === 0 ? (
            <p className="border border-gray-200 bg-white p-4 text-gray-600">
              No markets currently have sufficient live data across required sources.
            </p>
          ) : (
            <div className="space-y-3">
              {topOpportunities.map((item) => (
                <div
                  key={item.market_id}
                  className={`border-l-4 border-gray-300 p-4 ${signalClasses(
                    item.signal,
                    item.status,
                  )}`}
                >
                  <div className="font-semibold">{item.market_id}</div>
                  <div className="mt-1 text-sm">
                    asset_class={item.asset_class} | signal={item.signal} | strength=
                    {formatPercent(item.signal_adjustment)} | edge=
                    {formatPercent(item.edge)} | tradeable=
                    {item.tradeable ? "yes" : "no"} | inflation=
                    {formatNumber(item.signal_inputs?.inflation_trend, 4)} | rate=
                    {formatNumber(item.signal_inputs?.rate_trend, 4)} | momentum=
                    {formatNumber(item.signal_inputs?.momentum, 4)} | deviation=
                    {formatNumber(item.signal_inputs?.deviation, 4)} | dislocation=
                    {formatNumber(item.signal_inputs?.dislocation_signal, 4)}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {ranked.length > 0 ? (
          <section className="space-y-3">
            <h2 className="text-xl font-semibold">Real Edge Ranking</h2>
            <div className="space-y-2">
              {ranked.map((item) => {
                const width = `${Math.min(Math.abs(item.edge ?? 0) * 100, 100)}%`;
                return (
                  <div key={item.market_id} className="grid gap-2 md:grid-cols-[18rem_1fr_6rem]">
                    <div className="truncate text-sm font-medium">{item.market_id}</div>
                    <div className="h-6 bg-gray-200">
                      <div
                        className={
                          item.signal === "BUY_NO"
                            ? "h-6 bg-red-600"
                            : "h-6 bg-green-700"
                        }
                        style={{ width }}
                      />
                    </div>
                    <div className="text-sm tabular-nums">{formatPercent(item.edge)}</div>
                  </div>
                );
              })}
            </div>
          </section>
        ) : null}

        <section className="space-y-3">
          <h2 className="text-xl font-semibold">Scan Table</h2>
          <div className="overflow-x-auto border border-gray-200 bg-white">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr>
                  {[
                    "market_id",
                    "asset_class",
                    "status",
                    "p_market",
                    "p_model",
                    "edge",
                    "strength",
                    "inflation_trend",
                    "rate_trend",
                    "momentum",
                    "deviation",
                    "dislocation",
                    "signal",
                    "tradeable",
                    "reason",
                  ].map((heading) => (
                    <th key={heading} className="border-b border-gray-300 p-3">
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {results.map((item) => (
                  <tr
                    key={item.market_id}
                    className={signalClasses(item.signal, item.status)}
                  >
                    <td className="border-b border-gray-200 p-3 font-semibold">
                      {item.market_id}
                    </td>
                    <td className="border-b border-gray-200 p-3">{item.asset_class}</td>
                    <td className="border-b border-gray-200 p-3">{item.status}</td>
                    <td className="border-b border-gray-200 p-3">
                      {formatNumber(item.p_market)}
                    </td>
                    <td className="border-b border-gray-200 p-3">
                      {formatNumber(item.p_model)}
                    </td>
                    <td className="border-b border-gray-200 p-3">
                      {formatPercent(item.edge)}
                    </td>
                    <td className="border-b border-gray-200 p-3">
                      {formatPercent(item.signal_adjustment)}
                    </td>
                    <td className="border-b border-gray-200 p-3">
                      {formatNumber(item.signal_inputs?.inflation_trend, 4)}
                    </td>
                    <td className="border-b border-gray-200 p-3">
                      {formatNumber(item.signal_inputs?.rate_trend, 4)}
                    </td>
                    <td className="border-b border-gray-200 p-3">
                      {formatNumber(item.signal_inputs?.momentum, 4)}
                    </td>
                    <td className="border-b border-gray-200 p-3">
                      {formatNumber(item.signal_inputs?.deviation, 4)}
                    </td>
                    <td className="border-b border-gray-200 p-3">
                      {formatNumber(item.signal_inputs?.dislocation_signal, 4)}
                    </td>
                    <td className="border-b border-gray-200 p-3 font-semibold">
                      {item.signal}
                    </td>
                    <td className="border-b border-gray-200 p-3">
                      {item.tradeable ? "yes" : "no"}
                    </td>
                    <td className="border-b border-gray-200 p-3">{item.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </main>
  );
}
