"""
XIRR (Extended Internal Rate of Return) for irregular cash flows.
Returns annualized return as decimal (e.g. 0.15 = 15%).
"""

from __future__ import annotations

from datetime import date
from typing import Optional

import pandas as pd


def _to_date(d) -> date:
    if isinstance(d, date) and not isinstance(d, pd.Timestamp):
        return d
    if hasattr(d, "date"):
        return d.date()
    return pd.Timestamp(d).date()


def compute_xirr(dates: list, amounts: list[float]) -> Optional[float]:
    """
    XIRR for irregular cash flows. Solves for r: sum(amount_i / (1+r)^(days_i/365)) = 0.
    dates: list of date-like; amounts: list of float (negative = outflow, positive = inflow).
    Returns annualized rate as decimal (e.g. 0.12 = 12%) or None if not computable.
    """
    if not dates or not amounts or len(dates) != len(amounts):
        return None
    base = _to_date(dates[0])
    days = [( _to_date(d) - base).days for d in dates]
    try:
        from scipy.optimize import newton
    except ImportError:
        return _xirr_bisect(days, amounts)
    def pv(r: float) -> float:
        if abs(r) >= 1.0:
            return 1e20
        return sum(a / ((1.0 + r) ** (d / 365.0)) for a, d in zip(amounts, days))
    try:
        r = newton(pv, 0.0, tol=1e-8, maxiter=200)
        if -0.99 < r < 10.0:
            return round(r, 6)
        return None
    except (RuntimeError, ValueError, OverflowError):
        return _xirr_bisect(days, amounts)


def _xirr_bisect(days: list[int], amounts: list[float]) -> Optional[float]:
    """Fallback when scipy not available: bisect for r in (-0.99, 10)."""
    def pv(r: float) -> float:
        return sum(a / ((1.0 + r) ** (d / 365.0)) for a, d in zip(amounts, days))
    lo, hi = -0.99, 10.0
    pv_lo, pv_hi = pv(lo), pv(hi)
    if pv_lo * pv_hi > 0:
        return None
    for _ in range(100):
        mid = (lo + hi) / 2
        pv_mid = pv(mid)
        if abs(pv_mid) < 1e-6:
            return round(mid, 6)
        if pv_mid * pv_lo < 0:
            hi, pv_hi = mid, pv_mid
        else:
            lo, pv_lo = mid, pv_mid
    return round((lo + hi) / 2, 6)


def _price_ok(row, price_key: str = "price", qty_key: str = "quantity") -> bool:
    """True if price and quantity are valid (not NA) for XIRR."""
    p, q = row.get(price_key), row.get(qty_key)
    if pd.isna(p) or pd.isna(q):
        return False
    try:
        if float(p) != float(p) or float(q) != float(q):  # NaN check
            return False
    except (TypeError, ValueError):
        return False
    return True


def cashflows_from_trades(
    trades: pd.DataFrame,
    open_positions: pd.DataFrame,
    current_values: dict[str, float],
    as_of_date,
) -> tuple[list, list[float]]:
    """
    Build (dates, amounts) for XIRR from trades and open positions.
    Buys = negative, sells = positive. Terminal = current value of open positions at as_of_date.
    Skips trades where price or quantity is NA.
    """
    dates: list = []
    amounts: list[float] = []
    for _, row in trades.iterrows():
        if not _price_ok(row):
            continue
        dt = row["trade_time"]
        if hasattr(dt, "date"):
            d = dt.date()
        else:
            d = pd.Timestamp(dt).date()
        val = float(row["quantity"]) * float(row["price"])
        if str(row["transaction_type"]).upper() == "BUY":
            amounts.append(-val)
        else:
            amounts.append(val)
        dates.append(d)
    total_current = sum(current_values.get(str(s).strip().upper(), 0.0) for s in open_positions["symbol"])
    if total_current != 0 and as_of_date is not None:
        d = _to_date(as_of_date)
        dates.append(d)
        amounts.append(total_current)
    return dates, amounts


def cashflows_per_symbol(
    trades: pd.DataFrame,
    symbol: str,
    current_value: Optional[float],
    as_of_date,
) -> tuple[list, list[float]]:
    """Cash flows for one symbol: buys (negative), sells (positive), terminal (current value if open). Skips trades where price or quantity is NA."""
    sym = str(symbol).strip().upper()
    dates: list = []
    amounts: list[float] = []
    for _, row in trades.iterrows():
        if str(row["trading_symbol"]).strip().upper() != sym:
            continue
        if not _price_ok(row):
            continue
        dt = row["trade_time"]
        d = _to_date(dt) if hasattr(dt, "date") else pd.Timestamp(dt).date()
        val = float(row["quantity"]) * float(row["price"])
        if str(row["transaction_type"]).upper() == "BUY":
            amounts.append(-val)
        else:
            amounts.append(val)
        dates.append(d)
    if (
        current_value is not None
        and not pd.isna(current_value)
        and current_value != 0
        and as_of_date is not None
    ):
        dates.append(_to_date(as_of_date))
        amounts.append(current_value)
    return dates, amounts
