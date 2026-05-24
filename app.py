from __future__ import annotations

import altair as alt
import pandas as pd
import requests
import streamlit as st


API_URL = "http://127.0.0.1:8000"
SCAN_URL = f"{API_URL}/scan"


def fetch_scan_payload() -> dict[str, object]:
    response = requests.get(SCAN_URL, timeout=30)
    response.raise_for_status()
    return response.json()


def render_data_source_status(status: dict[str, str]) -> None:
    st.subheader("Data Source Status")
    columns = st.columns(4)
    for idx, source in enumerate(["kalshi", "macro", "crypto", "snapshots"]):
        value = str(status.get(source, "fail")).upper()
        if value.startswith("DISABLED"):
            state = "DISABLED"
        elif value in {"LIVE", "FRED", "COINGECKO", "SEEDED"}:
            state = "LIVE"
        else:
            state = "FAIL"
        columns[idx].metric(source.capitalize(), state, delta=value)


def format_evidence_list(value: object) -> str:
    if isinstance(value, list) and value:
        return ", ".join(str(item) for item in value)
    return "-"


def format_outcome(item: dict[str, object]) -> str:
    if item.get("tradeable") is True:
        return "tradeable"
    if item.get("status") != "ok":
        return "insufficient quote"
    snapshot_status = item.get("snapshot_signal_status")
    domain_status = item.get("domain_signal_status")
    if domain_status == "model_missing" and snapshot_status == "insufficient_history":
        return "no domain model; snapshot history insufficient"
    if snapshot_status == "insufficient_history":
        return "snapshot history insufficient"
    if snapshot_status == "flat_history":
        return "snapshot history exists; no movement"
    if float(item.get("edge") or 0.0) != 0.0:
        return "edge below cost threshold"
    if domain_status == "model_missing":
        return "no domain model exists"
    return str(item.get("reason") or "-")


def render_strongest_real_signals(results: list[dict[str, object]]) -> None:
    usable = [
        item
        for item in results
        if item.get("status") == "ok" and item.get("tradeable") is True
    ]
    strongest = sorted(
        usable,
        key=lambda item: float(item.get("expected_profit_on_position") or 0.0),
        reverse=True,
    )[:5]
    st.subheader("Most Profitable Trades")
    if not strongest:
        st.info("No markets currently have sufficient live data across required sources.")
        return
    for item in strongest:
        signal = str(item.get("signal"))
        color = "#98a2b3"
        if signal == "BUY_YES":
            color = "#027a48"
        elif signal == "BUY_NO":
            color = "#b42318"
        st.markdown(
            (
                f"<div style='border-left:6px solid {color}; padding:0.7rem 1rem; "
                "margin-bottom:0.6rem; background:#f8fafc;'>"
                f"<strong>{item['market_id']}</strong><br>"
                f"domain={item.get('domain') or item.get('asset_class')} | "
                f"model={item.get('domain_model_name') or '-'} | "
                f"model_status={item.get('domain_signal_status') or '-'} | signal={signal} | "
                f"domain_evidence={format_evidence_list(item.get('domain_evidence_used'))} | "
                f"evidence={format_evidence_list(item.get('evidence_sources_used'))} | "
                f"missing={format_evidence_list(item.get('missing_evidence_sources'))} | "
                f"gross_edge={float(item['edge']):.2%} | "
                f"domain_adj={float(item.get('domain_signal_adjustment') or 0.0):.2%} | "
                f"snapshot_adj={float(item.get('snapshot_signal_adjustment') or 0.0):.2%} | "
                f"microstructure_adj={float(item.get('microstructure_signal_adjustment') or 0.0):.2%} | "
                f"net_profit={float(item.get('expected_profit_per_contract') or 0.0):.2%} | "
                f"position_profit="
                f"{float(item.get('expected_profit_on_position') or 0.0):.2%} | "
                f"inflation={item['signal_inputs'].get('inflation_trend')} | "
                f"rate={item['signal_inputs'].get('rate_trend')} | "
                f"momentum={item['signal_inputs'].get('momentum')}"
                f" | state={format_outcome(item)}"
                "</div>"
            ),
            unsafe_allow_html=True,
        )


def render_results_table(results: list[dict[str, object]]) -> None:
    rows = []
    for body in results:
        signal = str(body.get("signal", "insufficient_data"))
        status = str(body.get("status", "insufficient_data"))
        signal_style = "color:#475467;font-weight:700;"
        row_style = "background:#f9fafb;"
        if signal == "BUY_YES":
            row_style = "background:#ecfdf3;"
            signal_style = "color:#027a48;font-weight:700;"
        elif signal == "BUY_NO":
            row_style = "background:#fef3f2;"
            signal_style = "color:#b42318;font-weight:700;"
        elif status != "ok":
            row_style = "background:#f2f4f7;"

        signal_inputs = body.get("signal_inputs", {})
        rows.append(
            """
            <tr style="{row_style}">
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0; font-weight:600;">{market_id}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{domain}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{stable_id}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{domain_model}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{domain_signal_status}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{domain_confidence}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{domain_evidence}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{domain_missing}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{snapshot_signal_status}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{prior_snapshot_count}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{status}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{evidence_used}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{missing_evidence}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{p_market}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{p_model}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{yes_bid}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{yes_ask}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{last_price}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{edge}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{domain_adj}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{snapshot_adj}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{microstructure_adj}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{net_profit}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{position_profit}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{inflation}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{rate}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{momentum}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{rolling_mean}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{deviation}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{rolling_std}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{outcome}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0; {signal_style}">{signal}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{reason}</td>
            </tr>
            """.format(
                row_style=row_style,
                market_id=str(body.get("market_id", "")),
                stable_id=str(body.get("stable_id") or body.get("market_id") or ""),
                domain=str(body.get("domain") or body.get("asset_class") or ""),
                domain_model=str(body.get("domain_model_name") or "-"),
                domain_signal_status=str(body.get("domain_signal_status") or "-"),
                domain_confidence=(
                    "-"
                    if body.get("domain_confidence") is None
                    else f"{float(body['domain_confidence']):.2%}"
                ),
                domain_evidence=format_evidence_list(body.get("domain_evidence_used")),
                domain_missing=format_evidence_list(body.get("domain_missing_evidence")),
                snapshot_signal_status=str(body.get("snapshot_signal_status") or "-"),
                prior_snapshot_count=str(body.get("prior_snapshot_count") or 0),
                status=status,
                evidence_used=format_evidence_list(body.get("evidence_sources_used")),
                missing_evidence=format_evidence_list(body.get("missing_evidence_sources")),
                p_market="-" if body.get("p_market") is None else f"{float(body['p_market']):.3f}",
                p_model="-" if body.get("p_model") is None else f"{float(body['p_model']):.3f}",
                yes_bid="-" if body.get("yes_bid") is None else f"{float(body['yes_bid']):.3f}",
                yes_ask="-" if body.get("yes_ask") is None else f"{float(body['yes_ask']):.3f}",
                last_price="-" if body.get("last_price") is None else f"{float(body['last_price']):.3f}",
                edge="-" if body.get("edge") is None else f"{float(body['edge']):.2%}",
                domain_adj=(
                    "-"
                    if body.get("domain_signal_adjustment") is None
                    else f"{float(body['domain_signal_adjustment']):.2%}"
                ),
                snapshot_adj=(
                    "-"
                    if body.get("snapshot_signal_adjustment") is None
                    else f"{float(body['snapshot_signal_adjustment']):.2%}"
                ),
                microstructure_adj=(
                    "-"
                    if body.get("microstructure_signal_adjustment") is None
                    else f"{float(body['microstructure_signal_adjustment']):.2%}"
                ),
                net_profit=(
                    "-"
                    if body.get("expected_profit_per_contract") is None
                    else f"{float(body['expected_profit_per_contract']):.2%}"
                ),
                position_profit=(
                    "-"
                    if body.get("expected_profit_on_position") is None
                    else f"{float(body['expected_profit_on_position']):.2%}"
                ),
                inflation="-" if signal_inputs.get("inflation_trend") is None else f"{float(signal_inputs['inflation_trend']):.4f}",
                rate="-" if signal_inputs.get("rate_trend") is None else f"{float(signal_inputs['rate_trend']):.4f}",
                momentum="-" if signal_inputs.get("momentum") is None else f"{float(signal_inputs['momentum']):.4f}",
                rolling_mean="-" if signal_inputs.get("rolling_mean") is None else f"{float(signal_inputs['rolling_mean']):.4f}",
                deviation="-" if signal_inputs.get("deviation") is None else f"{float(signal_inputs['deviation']):.4f}",
                rolling_std="-" if signal_inputs.get("rolling_std") is None else f"{float(signal_inputs['rolling_std']):.4f}",
                outcome=format_outcome(body),
                signal_style=signal_style,
                signal=signal,
                reason=str(body.get("reason") or body.get("domain_explanation") or ""),
            )
        )

    st.markdown(
        """
        <table style="width:100%; border-collapse:collapse; margin-top:0.75rem;">
          <thead>
            <tr>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">market_id</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">domain</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">stable_id</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">domain_model</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">domain_signal_status</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">domain_confidence</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">domain_evidence</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">domain_missing</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">snapshot_signal_status</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">prior_snapshot_count</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">status</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">evidence_used</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">missing_evidence</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">p_market</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">p_model</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">yes_bid</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">yes_ask</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">last_price</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">edge</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">domain_adj</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">snapshot_adj</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">microstructure_adj</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">net_profit</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">position_profit</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">inflation_trend</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">rate_trend</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">momentum</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">rolling_mean</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">deviation</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">rolling_std</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">outcome</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">signal</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">reason</th>
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
        """.format(rows="".join(rows)),
        unsafe_allow_html=True,
    )


def render_edge_chart(results: list[dict[str, object]]) -> None:
    usable = [item for item in results if item.get("status") == "ok" and item.get("edge") is not None]
    if not usable:
        return
    frame = pd.DataFrame(
        {
            "market_id": [item["market_id"] for item in usable],
            "edge": [float(item.get("expected_profit_per_contract") or 0.0) for item in usable],
            "signal": [item["signal"] for item in usable],
        }
    )
    chart = (
        alt.Chart(frame)
        .mark_bar()
        .encode(
            x=alt.X("edge:Q", title="Net Profit"),
            y=alt.Y("market_id:N", sort="-x", title="Market"),
            color=alt.Color("signal:N", scale=alt.Scale(domain=["BUY_YES", "HOLD", "BUY_NO"], range=["#027a48", "#98a2b3", "#b42318"])),
            tooltip=["market_id:N", "edge:Q", "signal:N"],
        )
        .properties(height=max(220, 28 * len(frame)))
    )
    st.subheader("Profit Ranking")
    st.altair_chart(chart, use_container_width=True)


def main() -> None:
    st.set_page_config(page_title="Kalsher Scanner", page_icon="📈", layout="wide")
    st.title("Kalsher Market Scanner")
    st.caption("Live Kalshi scan with market-domain evidence routing across external and snapshot signals.")

    if "scan_payload" not in st.session_state:
        st.session_state["scan_payload"] = None

    if st.button("Scan Markets", type="primary"):
        try:
            st.session_state["scan_payload"] = fetch_scan_payload()
        except requests.RequestException as exc:
            st.error(f"Scan failed: {exc}")
            return

    payload = st.session_state.get("scan_payload")
    if not payload:
        st.info("Run a scan to load live markets.")
        return

    results = list(payload.get("markets", []))
    statuses = dict(payload.get("data_source_status", {}))
    render_data_source_status(statuses)

    metric_cols = st.columns(4)
    metric_cols[0].metric("Markets", len(results))
    metric_cols[1].metric("Live Models", sum(item.get("status") == "ok" for item in results))
    metric_cols[2].metric("Insufficient Data", sum(item.get("status") != "ok" for item in results))
    metric_cols[3].metric("Tradeable", sum(bool(item.get("tradeable", False)) for item in results))

    diag_cols = st.columns(6)
    for idx, (label, key) in enumerate(
        [
            ("Pages", "pages_fetched"),
            ("Fetched", "markets_fetched"),
            ("Active", "active_markets"),
            ("Usable", "usable_quotes"),
            ("Rankable", "rankable_quotes"),
            ("Snapshot", "snapshot_status"),
        ]
    ):
        diag_cols[idx].metric(label, payload.get(key, "-"))
    st.caption(f"Domain counts: {payload.get('domain_counts', {})}")
    st.caption(f"Missing model counts: {payload.get('missing_model_counts', {})}")
    st.caption(f"Domain model statuses: {payload.get('domain_model_status_counts', {})}")
    st.caption(
        "Adjustment coverage: "
        f"domain={payload.get('markets_with_domain_adj', 0)}, "
        f"snapshot={payload.get('markets_with_snapshot_adj', 0)}, "
        f"microstructure={payload.get('markets_with_microstructure_adj', 0)}, "
        f"any={payload.get('markets_with_any_adjustment', 0)}"
    )

    coverage_cols = st.columns(6)
    model_names = {
        "Crypto": "CryptoDomainModel",
        "Macro": "MacroDomainModel",
        "Sports": "SportsDomainModel",
        "Politics": "PoliticsDomainModel",
        "Culture": "CultureDomainModel",
        "Weather": "WeatherDomainModel",
    }
    for idx, (label, model_name) in enumerate(model_names.items()):
        handled = [item for item in results if item.get("domain_model_name") == model_name]
        statuses_for_model = {str(item.get("domain_signal_status")) for item in handled}
        state = "active"
        if "active" not in statuses_for_model:
            if "source_failed" in statuses_for_model:
                state = "failed"
            elif "model_missing" in statuses_for_model:
                state = "missing"
            elif "insufficient_data" in statuses_for_model:
                state = "insufficient"
            else:
                state = "inactive"
        coverage_cols[idx].metric(label, state, delta=str(len(handled)))

    render_strongest_real_signals(results)
    render_edge_chart(results)

    st.subheader("Scan Table")
    render_results_table(results)

    with st.expander("Full API Payload"):
        st.json(payload)


if __name__ == "__main__":
    main()
