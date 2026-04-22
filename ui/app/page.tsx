export default async function Home() {
  const data = [
    { market: "MKT-001", pMarket: 0.42, pModel: 0.48, edge: 0.06, signal: "BUY_YES" },
    { market: "MKT-002", pMarket: 0.63, pModel: 0.58, edge: -0.05, signal: "BUY_NO" },
  ];

  return (
    <main style={{ padding: 24, fontFamily: "Arial, sans-serif" }}>
      <h1>Kalsher Mispricing Dashboard</h1>
      <p>Market-implied vs model probability with uncertainty-aware signaling.</p>
      <table border={1} cellPadding={8}>
        <thead>
          <tr>
            <th>Market</th>
            <th>P_market</th>
            <th>P_model</th>
            <th>Edge</th>
            <th>Signal</th>
          </tr>
        </thead>
        <tbody>
          {data.map((r) => (
            <tr key={r.market}>
              <td>{r.market}</td>
              <td>{r.pMarket.toFixed(2)}</td>
              <td>{r.pModel.toFixed(2)}</td>
              <td>{r.edge.toFixed(2)}</td>
              <td>{r.signal}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </main>
  );
}
