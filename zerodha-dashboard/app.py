"""
Zerodha Trade Analysis Dashboard — Streamlit app.
Upload multiple tradebook CSVs, view summary (open positions, period change, XIRR) and performance.
P&L color-coded (green/red); charts for positions and performance.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from data_loader import load_tradebook_files
from ltp_fetcher import fetch_historical_close_bulk, fetch_ltp_bulk
from performance import compute_realized_pnl
from positions import compute_open_positions
from xirr import cashflows_from_trades, cashflows_per_symbol, compute_xirr

st.set_page_config(page_title="Zerodha Trade Analysis", layout="wide")

# Session state: merged trades and LTP cache
if "trades" not in st.session_state:
    st.session_state.trades = None
if "ltp_cache" not in st.session_state:
    st.session_state.ltp_cache = {}

# Sidebar: upload
st.sidebar.title("Zerodha Tradebook")
st.sidebar.caption("Upload one or more Zerodha tradebook CSV files.")
uploaded = st.sidebar.file_uploader(
    "Choose CSV file(s)",
    type=["csv"],
    accept_multiple_files=True,
)

if st.sidebar.button("Clear data & reset", type="secondary"):
    st.session_state.trades = None
    st.session_state.ltp_cache = {}
    st.rerun()

if uploaded:
    files = [(f.name, f.getvalue()) for f in uploaded]
    try:
        trades_df = load_tradebook_files(files)
        st.session_state.trades = trades_df
        st.sidebar.success(f"Loaded {len(trades_df)} trades from {len(uploaded)} file(s).")
    except Exception as e:
        st.sidebar.error(str(e))
        st.session_state.trades = None

trades = st.session_state.trades

if trades is None or trades.empty:
    st.info(
        "Upload one or more Zerodha tradebook CSV files using the sidebar. "
        "Export from Zerodha Console → Reports → Tradebook → Download CSV (keep as CSV, do not convert to Excel)."
    )
    st.stop()

# ---- Helpers: P&L color coding ----
def _pnl_cell_style(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    try:
        v = float(val)
        if v > 0:
            return "background-color: #d4edda; color: #155724;"  # green
        if v < 0:
            return "background-color: #f8d7da; color: #721c24;"  # red
    except (TypeError, ValueError):
        pass
    return ""


# Tabs
tab1, tab2 = st.tabs(["Summary", "Performance analysis"])

with tab1:
    st.subheader("Portfolio summary")
    open_pos = compute_open_positions(trades)
    if open_pos.empty:
        st.write("No open positions.")
    else:
        symbols = open_pos["symbol"].tolist()
        if st.button("Refresh LTP", key="refresh_ltp"):
            st.session_state.ltp_cache = {}
        ltp_map = st.session_state.ltp_cache
        missing = [s for s in symbols if s not in ltp_map]
        if missing:
            with st.spinner("Fetching LTP…"):
                new_ltp = fetch_ltp_bulk(missing)
                ltp_map.update(new_ltp)
                st.session_state.ltp_cache = ltp_map

        def ltp_or_na(sym):
            p = st.session_state.ltp_cache.get(sym)
            return p if p is not None else None

        open_pos = open_pos.copy()
        open_pos["ltp"] = open_pos["symbol"].map(ltp_or_na)
        open_pos["current_value"] = open_pos.apply(
            lambda r: round(r["quantity"] * r["ltp"], 2) if r["ltp"] is not None else None,
            axis=1,
        )
        open_pos["unrealized_pnl"] = open_pos.apply(
            lambda r: round(r["current_value"] - r["cost_value"], 2) if r["current_value"] is not None else None,
            axis=1,
        )

        today = date.today()
        period_option = st.selectbox(
            "Change period",
            ["1 Day", "1 Week", "1 Month", "1 Year", "All time"],
            index=0,
            key="summary_period",
        )
        period_days = {"1 Day": 1, "1 Week": 7, "1 Month": 30, "1 Year": 365, "All time": None}[period_option]
        current_value_total = open_pos["current_value"].sum()
        cost_value_total = open_pos["cost_value"].sum()

        if period_days is not None and current_value_total and current_value_total > 0:
            as_of = today - timedelta(days=period_days)
            with st.spinner(f"Fetching prices as of {as_of}…"):
                hist = fetch_historical_close_bulk(symbols, as_of)
            value_then = 0.0
            for _, r in open_pos.iterrows():
                sym = r["symbol"]
                qty = r["quantity"]
                p = hist.get(sym)
                if p is not None and p > 0:
                    value_then += qty * p
            if value_then > 0:
                change = current_value_total - value_then
                pct = (change / value_then) * 100
                st.metric(
                    f"Portfolio change ({period_option})",
                    f"₹{change:,.2f} ({pct:+.2f}%)",
                    delta=f"{pct:+.2f}%",
                )
            else:
                st.caption(f"Could not compute change for {period_option} (missing historical prices).")
        else:
            if period_option == "All time":
                change = current_value_total - cost_value_total if current_value_total else 0
                pct = (change / cost_value_total * 100) if cost_value_total else 0
                st.metric("Unrealized P&L (all time)", f"₹{change:,.2f} ({pct:+.2f}%)", delta=f"{pct:+.2f}%")

        # XIRR all time
        # Only include positions with valid current value (skip NA) for XIRR terminal
        current_values_dict = {
            str(r["symbol"]).strip().upper(): r["current_value"]
            for _, r in open_pos.iterrows()
            if r["current_value"] is not None and not (isinstance(r["current_value"], float) and pd.isna(r["current_value"]))
        }
        dates_all, amounts_all = cashflows_from_trades(trades, open_pos, current_values_dict, today)
        xirr_all = compute_xirr(dates_all, amounts_all)
        if xirr_all is not None:
            st.metric("XIRR (all time)", f"{xirr_all * 100:.2f}%")
        else:
            st.caption("XIRR (all time): Not computable (need both inflows and outflows).")

        # XIRR per symbol for inline column
        open_pos["xirr_pct"] = None
        for i, r in open_pos.iterrows():
            d, a = cashflows_per_symbol(trades, r["symbol"], r["current_value"], today)
            xr = compute_xirr(d, a)
            open_pos.at[i, "xirr_pct"] = (xr * 100) if xr is not None else None

        # Graph: Unrealized P&L by symbol (bar)
        plot_df = open_pos.copy()
        plot_df["unrealized_pnl_num"] = plot_df["unrealized_pnl"]
        plot_df = plot_df[plot_df["unrealized_pnl_num"].notna()]
        if not plot_df.empty:
            fig = px.bar(
                plot_df.sort_values("unrealized_pnl_num", ascending=True),
                x="symbol",
                y="unrealized_pnl_num",
                title="Unrealized P&L by symbol",
                labels={"unrealized_pnl_num": "Unrealized P&L (₹)", "symbol": "Symbol"},
                color="unrealized_pnl_num",
                color_continuous_scale=["#c0392b", "#fff", "#27ae60"],
                color_continuous_midpoint=0,
            )
            fig.update_layout(showlegend=False, xaxis_tickangle=-45)
            st.plotly_chart(fig, use_container_width=True)

        # Table with color-coded P&L and XIRR inline
        display_df = open_pos.copy()
        display_df["ltp_str"] = display_df["ltp"].apply(
            lambda x: "NA" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{float(x):.2f}"
        )
        display_df["current_value_str"] = display_df["current_value"].apply(
            lambda x: "NA" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{float(x):,.2f}"
        )
        display_df["unrealized_pnl_str"] = display_df["unrealized_pnl"].apply(
            lambda x: "NA" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{float(x):,.2f}"
        )
        display_df["xirr_str"] = display_df["xirr_pct"].apply(
            lambda x: "—" if x is None or (isinstance(x, float) and pd.isna(x)) else f"{float(x):.2f}%"
        )
        out = display_df[["symbol", "quantity", "avg_cost", "cost_value", "ltp_str", "current_value_str", "unrealized_pnl_str", "xirr_str"]].copy()
        out.columns = ["Symbol", "Quantity", "Avg cost", "Cost value", "LTP", "Current value", "Unrealized P&L", "XIRR (%)"]
        styled = out.style.apply(
            lambda col: [_pnl_cell_style(open_pos["unrealized_pnl"].iloc[i]) for i in range(len(col))],
            subset=["Unrealized P&L"],
            axis=0,
        )
        st.dataframe(styled, use_container_width=True, hide_index=True)

with tab2:
    st.subheader("Performance analysis")
    include_intraday = st.radio(
        "Intraday trades",
        ["Include intraday trades", "Skip intraday trades"],
        index=0,
        horizontal=True,
    )
    include = include_intraday == "Include intraday trades"

    # Filter by segment (F&O, Currency) if column present
    perf_trades = trades
    if "segment" in trades.columns:
        skip_fno = st.checkbox("Skip F&O trades", value=False, key="skip_fno")
        skip_currency = st.checkbox("Skip Currency trades", value=False, key="skip_currency")
        if skip_fno:
            seg = perf_trades["segment"].astype(str).str.strip().str.upper()
            fno_segments = {"NFO", "BFO", "FNO", "FO", "NSE F&O", "BSE F&O"}
            mask = ~seg.isin(fno_segments) & ~seg.str.contains("F&O", na=False) & ~seg.str.contains("FNO", na=False)
            perf_trades = perf_trades[mask]
        if skip_currency:
            seg = perf_trades["segment"].astype(str).str.strip().str.upper()
            currency_segments = {"CDS", "CURRENCY", "CUR"}
            perf_trades = perf_trades[~seg.isin(currency_segments)]
    else:
        st.caption("Segment column not found; F&O / Currency filters unavailable.")

    closed_trades, summary_by_symbol, total_pnl, closed_count = compute_realized_pnl(perf_trades, include_intraday=include)

    # Metric with color
    st.markdown(
        f'<span style="font-size:1.2em;">Total realized P&L (₹)</span> '
        f'<span style="font-size:1.5em; font-weight:bold; color:{"#155724" if total_pnl >= 0 else "#721c24"};">{total_pnl:,.2f}</span>',
        unsafe_allow_html=True,
    )
    st.caption(f"Closed trades (in scope): {closed_count}")

    if summary_by_symbol.empty:
        st.write("No closed trades in scope.")
    else:
        # Graph: Realized P&L by symbol (bar)
        fig_sym = px.bar(
            summary_by_symbol.sort_values("realized_pnl", ascending=True),
            x="symbol",
            y="realized_pnl",
            title="Realized P&L by symbol",
            labels={"realized_pnl": "Realized P&L (₹)", "symbol": "Symbol"},
            color="realized_pnl",
            color_continuous_scale=["#c0392b", "#fff", "#27ae60"],
            color_continuous_midpoint=0,
        )
        fig_sym.update_layout(showlegend=False, xaxis_tickangle=-45)
        st.plotly_chart(fig_sym, use_container_width=True)

        # P&L over time (by sell date)
        closed_trades["sell_date"] = pd.to_datetime(closed_trades["sell_time"]).dt.date
        daily = closed_trades.groupby("sell_date", as_index=False)["realized_pnl"].sum()
        if len(daily) > 0:
            fig_time = px.bar(
                daily,
                x="sell_date",
                y="realized_pnl",
                title="Realized P&L by date",
                labels={"realized_pnl": "Realized P&L (₹)", "sell_date": "Date"},
                color="realized_pnl",
                color_continuous_scale=["#c0392b", "#fff", "#27ae60"],
                color_continuous_midpoint=0,
            )
            fig_time.update_layout(showlegend=False)
            st.plotly_chart(fig_time, use_container_width=True)

        # Summary table with color-coded P&L (keep numeric column so sort is by number)
        out_summary = summary_by_symbol[["symbol", "realized_pnl", "trade_count"]].copy()
        out_summary.columns = ["Symbol", "Realized P&L (₹)", "Trade count"]
        styled_summary = (
            out_summary.style
            .format({"Realized P&L (₹)": "{:,.2f}"})
            .apply(
                lambda col: [_pnl_cell_style(out_summary["Realized P&L (₹)"].iloc[i]) for i in range(len(col))],
                subset=["Realized P&L (₹)"],
                axis=0,
            )
        )
        st.dataframe(styled_summary, use_container_width=True, hide_index=True)

    if not closed_trades.empty:
        with st.expander("Show closed trade details"):
            out_det = closed_trades[["symbol", "sell_time", "quantity", "sell_value", "matched_buy_value", "realized_pnl", "is_intraday", "xirr_dates", "xirr_amounts"]].copy()
            xirr_pct = []
            for _, r in out_det.iterrows():
                xr = compute_xirr(r["xirr_dates"], r["xirr_amounts"])
                xirr_pct.append(xr * 100 if xr is not None else None)
            out_det["xirr_pct"] = xirr_pct
            out_det = out_det.drop(columns=["xirr_dates", "xirr_amounts"])
            out_det = out_det[["symbol", "sell_time", "quantity", "sell_value", "matched_buy_value", "realized_pnl", "xirr_pct", "is_intraday"]]
            out_det.columns = ["Symbol", "Sell time", "Quantity", "Sell value", "Matched buy value", "Realized P&L (₹)", "XIRR (%)", "Intraday"]
            styled_det = (
                out_det.style
                .format({"Realized P&L (₹)": "{:,.2f}", "Sell value": "{:,.2f}", "Matched buy value": "{:,.2f}", "XIRR (%)": lambda v: f"{v:.2f}%" if pd.notna(v) else "—"})
                .apply(
                    lambda col: [_pnl_cell_style(out_det["Realized P&L (₹)"].iloc[i]) for i in range(len(col))],
                    subset=["Realized P&L (₹)"],
                    axis=0,
                )
            )
            st.dataframe(styled_det, use_container_width=True, hide_index=True)
