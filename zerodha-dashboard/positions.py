"""
Compute open (long) positions from a deduplicated list of trades.
Uses FIFO for cost basis of remaining quantity.
"""

from __future__ import annotations

from typing import Any

import pandas as pd


def compute_open_positions(trades: pd.DataFrame) -> pd.DataFrame:
    """
    From a DataFrame of trades (columns: trading_symbol, trade_time, transaction_type,
    quantity, price; optionally product), compute open long positions.

    - Net quantity per symbol = sum(buys) - sum(sells). Only symbols with net > 0 are open.
    - Average cost = volume-weighted average of remaining (unmatched) buy cost.
    - Uses FIFO: sells consume earliest buys first; remaining quantity keeps remaining cost basis.

    Returns DataFrame with columns: symbol, quantity, avg_cost, cost_value.
    """
    if trades is None or trades.empty:
        return pd.DataFrame(columns=["symbol", "quantity", "avg_cost", "cost_value"])

    df = trades.sort_values("trade_time").copy()
    # Optional: filter by segment if present (e.g. only Equity)
    if "segment" in df.columns:
        seg = df["segment"].astype(str).str.strip().str.upper()
        if (seg != "").any():
            df = df[seg.isin(("", "EQ", "EQUITY"))]

    positions: dict[str, list[dict[str, Any]]] = {}

    for _, row in df.iterrows():
        sym = str(row["trading_symbol"]).strip()
        if not sym:
            continue
        qty = float(row["quantity"])
        price = float(row["price"])
        side = str(row["transaction_type"]).upper()

        if sym not in positions:
            positions[sym] = []  # list of lots: {"qty": float, "price": float}

        if side == "BUY":
            positions[sym].append({"qty": qty, "price": price})
        elif side == "SELL":
            remaining = qty
            while remaining > 0 and positions[sym]:
                lot = positions[sym][0]
                take = min(remaining, lot["qty"])
                lot["qty"] -= take
                remaining -= take
                if lot["qty"] <= 0:
                    positions[sym].pop(0)

    # Build result: only symbols with net quantity > 0
    rows = []
    for symbol, lots in positions.items():
        total_qty = sum(l["qty"] for l in lots)
        if total_qty <= 0:
            continue
        total_cost = sum(l["qty"] * l["price"] for l in lots)
        avg_cost = total_cost / total_qty
        rows.append({
            "symbol": symbol,
            "quantity": total_qty,
            "avg_cost": round(avg_cost, 2),
            "cost_value": round(total_cost, 2),
        })

    return pd.DataFrame(rows)
