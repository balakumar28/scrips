"""
Realized P&L from trade list: FIFO matching of sells to buys.
Intraday = buy and sell on the same day (all matched buy quantity bought on sell date).
"""

from __future__ import annotations

from typing import Any

import pandas as pd


def _trade_date(ts: pd.Timestamp) -> str:
    return ts.date().isoformat() if hasattr(ts, "date") else str(ts)[:10]


def compute_realized_pnl(
    trades: pd.DataFrame,
    include_intraday: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame, float, int]:
    """
    Compute realized P&L using FIFO: each sell is matched to prior buys.
    Marks each closed trade as intraday or delivery (by product type or same-day inference).

    Args:
        trades: DataFrame with trading_symbol, trade_time, transaction_type, quantity, price;
                optional column: product (or product type).
        include_intraday: If False, exclude intraday trades from P&L and counts.

    Returns:
        - closed_trades: DataFrame with one row per sell leg: symbol, sell_time, quantity,
          sell_value, matched_buy_value, realized_pnl, is_intraday.
        - summary_by_symbol: DataFrame with columns symbol, realized_pnl, trade_count (respecting filter).
        - total_realized_pnl: Sum of realized P&L (respecting include_intraday).
        - closed_trade_count: Number of closed trade rows (respecting filter).
    """
    if trades is None or trades.empty:
        empty_closed = pd.DataFrame(columns=[
            "symbol", "sell_time", "quantity", "sell_value", "matched_buy_value",
            "realized_pnl", "is_intraday", "xirr_dates", "xirr_amounts"
        ])
        empty_summary = pd.DataFrame(columns=["symbol", "realized_pnl", "trade_count"])
        return empty_closed, empty_summary, 0.0, 0

    df = trades.sort_values("trade_time").copy()

    # FIFO: per symbol, list of buy lots {qty, price, trade_time}
    lots: dict[str, list[dict[str, Any]]] = {}
    closed_rows: list[dict[str, Any]] = []

    for _, row in df.iterrows():
        sym = str(row["trading_symbol"]).strip()
        if not sym:
            continue
        qty = float(row["quantity"])
        price = float(row["price"])
        trade_time = row["trade_time"]
        side = str(row["transaction_type"]).upper()

        if sym not in lots:
            lots[sym] = []

        if side == "BUY":
            lots[sym].append({"qty": qty, "price": price, "trade_time": trade_time})
        elif side == "SELL":
            # Skip from closed_trades / XIRR when price or quantity is NA
            price_ok = not (pd.isna(price) or pd.isna(qty))
            sell_value = qty * price
            remaining = qty
            matched_buy_value = 0.0
            sell_date = _trade_date(trade_time)
            all_matched_same_day = True
            consumed_qty = 0.0
            xirr_dates: list = []
            xirr_amounts: list = []

            while remaining > 0 and lots[sym]:
                lot = lots[sym][0]
                take = min(remaining, lot["qty"])
                if _trade_date(lot["trade_time"]) != sell_date:
                    all_matched_same_day = False
                amt = take * lot["price"]
                matched_buy_value += amt
                consumed_qty += take
                if price_ok and not pd.isna(lot.get("price")):
                    xirr_dates.append(lot["trade_time"])
                    xirr_amounts.append(-amt)
                lot["qty"] -= take
                remaining -= take
                if lot["qty"] <= 0:
                    lots[sym].pop(0)

            if price_ok:
                xirr_dates.append(trade_time)
                xirr_amounts.append(sell_value)
            realized = sell_value - matched_buy_value
            closed_rows.append({
                "symbol": sym,
                "sell_time": trade_time,
                "quantity": qty,
                "sell_value": round(sell_value, 2),
                "matched_buy_value": round(matched_buy_value, 2),
                "realized_pnl": round(realized, 2),
                "is_intraday": bool(all_matched_same_day and consumed_qty > 0),
                "xirr_dates": xirr_dates,
                "xirr_amounts": xirr_amounts,
            })

    closed_trades = pd.DataFrame(closed_rows)

    if closed_trades.empty:
        summary_by_symbol = pd.DataFrame(columns=["symbol", "realized_pnl", "trade_count"])
        return closed_trades, summary_by_symbol, 0.0, 0

    # Filter by intraday
    if not include_intraday:
        closed_trades = closed_trades[~closed_trades["is_intraday"]].copy()

    if closed_trades.empty:
        summary_by_symbol = pd.DataFrame(columns=["symbol", "realized_pnl", "trade_count"])
        return closed_trades, summary_by_symbol, 0.0, 0

    total_realized_pnl = closed_trades["realized_pnl"].sum()
    summary_by_symbol = (
        closed_trades.groupby("symbol", as_index=False)
        .agg(realized_pnl=("realized_pnl", "sum"), trade_count=("realized_pnl", "count"))
        .rename(columns={"trade_count": "trade_count"})
    )
    summary_by_symbol["realized_pnl"] = summary_by_symbol["realized_pnl"].round(2)

    return closed_trades, summary_by_symbol, float(total_realized_pnl), len(closed_trades)


def get_realized_pnl_with_filter(
    trades: pd.DataFrame,
    include_intraday: bool,
) -> tuple[pd.DataFrame, pd.DataFrame, float, int]:
    """
    Convenience: same as compute_realized_pnl but returns closed_trades that
    are already filtered by include_intraday (so closed_trades only contains
    trades that count toward the summary).
    """
    closed_all, summary, total, count = compute_realized_pnl(trades, include_intraday=include_intraday)
    return closed_all, summary, total, count
