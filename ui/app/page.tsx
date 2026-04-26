export default function Home() {
  const data = [
    { market: "MKT-001", pMarket: 0.42, pModel: 0.48, edge: 0.06, signal: "BUY_YES" },
    { market: "MKT-002", pMarket: 0.63, pModel: 0.58, edge: -0.05, signal: "BUY_NO" },
  ];

  return (
    <main className="min-h-screen bg-gray-50 px-6 py-10 font-sans">
      <div className="mx-auto max-w-6xl space-y-8">
        <header className="space-y-2">
          <h1 className="text-4xl font-bold tracking-tight text-gray-950">
            Kalsher Mispricing Dashboard
          </h1>
          <p className="text-base leading-7 text-gray-600">
            Market-implied vs model probability with uncertainty-aware signaling.
          </p>
        </header>

        <section className="overflow-hidden rounded-xl bg-white p-6 shadow-sm ring-1 ring-gray-200">
          <table className="w-full border-separate border-spacing-0 overflow-hidden text-left">
            <thead className="bg-gray-100 text-sm font-semibold text-gray-700">
              <tr>
                <th className="border-b border-gray-200 px-5 py-3">Market</th>
                <th className="border-b border-gray-200 px-5 py-3">P_market</th>
                <th className="border-b border-gray-200 px-5 py-3">P_model</th>
                <th className="border-b border-gray-200 px-5 py-3">Edge</th>
                <th className="border-b border-gray-200 px-5 py-3">Signal</th>
              </tr>
            </thead>
            <tbody className="text-sm text-gray-900">
              {data.map((r) => (
                <tr key={r.market} className="odd:bg-white even:bg-gray-50">
                  <td className="border-b border-gray-100 px-5 py-4 font-medium text-gray-950">
                    {r.market}
                  </td>
                  <td className="border-b border-gray-100 px-5 py-4">
                    {r.pMarket.toFixed(2)}
                  </td>
                  <td className="border-b border-gray-100 px-5 py-4">
                    {r.pModel.toFixed(2)}
                  </td>
                  <td className="border-b border-gray-100 px-5 py-4">
                    {r.edge.toFixed(2)}
                  </td>
                  <td
                    className={`border-b border-gray-100 px-5 py-4 font-semibold ${
                      r.signal === "BUY_YES" ? "text-green-700" : "text-red-700"
                    }`}
                  >
                    {r.signal}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    </main>
  );
}
