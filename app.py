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
    columns = st.columns(3)
    for idx, source in enumerate(["kalshi", "macro", "crypto"]):
        value = str(status.get(source, "fail")).upper()
        state = "LIVE" if value in {"LIVE", "FRED", "COINGECKO"} else "FAIL"
        columns[idx].metric(source.capitalize(), state, delta=value)


def render_strongest_real_signals(results: list[dict[str, object]]) -> None:
    usable = [item for item in results if item.get("status") == "ok"]
    strongest = sorted(
        usable,
        key=lambda item: abs(float(item.get("signal_adjustment") or 0.0)),
        reverse=True,
    )[:5]
    st.subheader("Strongest Real Signals")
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
                f"asset_class={item['asset_class']} | signal={signal} | "
                f"edge={float(item['edge']):.2%} | "
                f"inflation={item['signal_inputs'].get('inflation_trend')} | "
                f"rate={item['signal_inputs'].get('rate_trend')} | "
                f"momentum={item['signal_inputs'].get('momentum')}"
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
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{asset_class}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{status}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{p_market}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{p_model}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{edge}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{inflation}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{rate}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{momentum}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0; {signal_style}">{signal}</td>
              <td style="padding:0.7rem; border-bottom:1px solid #eaecf0;">{reason}</td>
            </tr>
            """.format(
                row_style=row_style,
                market_id=str(body.get("market_id", "")),
                asset_class=str(body.get("asset_class", "")),
                status=status,
                p_market="-" if body.get("p_market") is None else f"{float(body['p_market']):.3f}",
                p_model="-" if body.get("p_model") is None else f"{float(body['p_model']):.3f}",
                edge="-" if body.get("edge") is None else f"{float(body['edge']):.2%}",
                inflation="-" if signal_inputs.get("inflation_trend") is None else f"{float(signal_inputs['inflation_trend']):.4f}",
                rate="-" if signal_inputs.get("rate_trend") is None else f"{float(signal_inputs['rate_trend']):.4f}",
                momentum="-" if signal_inputs.get("momentum") is None else f"{float(signal_inputs['momentum']):.4f}",
                signal_style=signal_style,
                signal=signal,
                reason=str(body.get("reason") or ""),
            )
        )

    st.markdown(
        """
        <table style="width:100%; border-collapse:collapse; margin-top:0.75rem;">
          <thead>
            <tr>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">market_id</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">asset_class</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">status</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">p_market</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">p_model</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">edge</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">inflation_trend</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">rate_trend</th>
              <th style="text-align:left; padding:0.7rem; border-bottom:1px solid #d0d5dd;">momentum</th>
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
            "edge": [float(item["edge"]) for item in usable],
            "signal": [item["signal"] for item in usable],
        }
    )
    chart = (
        alt.Chart(frame)
        .mark_bar()
        .encode(
            x=alt.X("edge:Q", title="Edge"),
            y=alt.Y("market_id:N", sort="-x", title="Market"),
            color=alt.Color("signal:N", scale=alt.Scale(domain=["BUY_YES", "HOLD", "BUY_NO"], range=["#027a48", "#98a2b3", "#b42318"])),
            tooltip=["market_id:N", "edge:Q", "signal:N"],
        )
        .properties(height=max(220, 28 * len(frame)))
    )
    st.subheader("Real Edge Ranking")
    st.altair_chart(chart, use_container_width=True)


def main() -> None:
    st.set_page_config(page_title="Kalsher Scanner", page_icon="📈", layout="wide")
    st.title("Kalsher Market Scanner")
    st.caption("Live Kalshi scan using real Kalshi, FRED, and CoinGecko inputs only.")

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

    render_strongest_real_signals(results)
    render_edge_chart(results)

    st.subheader("Scan Table")
    render_results_table(results)

    with st.expander("Full API Payload"):
        st.json(payload)


if __name__ == "__main__":
    main()
