"""
Fetch last traded price (LTP) for Indian equity symbols from a free source.
Returns None (display as NA) on any failure.
Uses yfinance with .NS (NSE) suffix; no API key required.
"""

from __future__ import annotations

from typing import Optional

# Optional: try yfinance first (common, no auth)
try:
    import yfinance as yf
    _HAS_YF = True
except ImportError:
    _HAS_YF = False


def _symbol_to_nse(symbol: str) -> str:
    """Map Zerodha/trading symbol to NSE ticker: strip, uppercase; yfinance uses .NS suffix."""
    s = str(symbol).strip().upper().replace(" ", "-").replace("_", "-")
    return s or ""


def fetch_ltp(symbol: str) -> Optional[float]:
    """
    Fetch LTP for one symbol. Symbol can be Zerodha-style (e.g. RELIANCE, INFY).
    Returns price or None (show as NA) on any failure.
    """
    nse_sym = _symbol_to_nse(symbol)
    if not nse_sym:
        return None
    ticker_str = f"{nse_sym}.NS"
    try:
        if not _HAS_YF:
            return None
        t = yf.Ticker(ticker_str)
        info = t.info
        if not info:
            return None
        # Prefer 'regularMarketPrice' or 'previousClose' or 'lastPrice'
        price = (
            info.get("regularMarketPrice")
            or info.get("currentPrice")
            or info.get("previousClose")
            or info.get("lastPrice")
        )
        if price is not None and isinstance(price, (int, float)) and price > 0:
            return round(float(price), 2)
        return None
    except Exception:
        return None


def fetch_ltp_bulk(symbols: list[str]) -> dict[str, Optional[float]]:
    """
    Fetch LTP for multiple symbols. Returns dict symbol -> price or None.
    On failure for a symbol, value is None (display as NA).
    """
    result: dict[str, Optional[float]] = {}
    for sym in symbols:
        if not str(sym).strip():
            continue
        key = str(sym).strip().upper()
        if key not in result:
            result[key] = fetch_ltp(sym)
    return result


def fetch_historical_close(symbol: str, as_of_date) -> Optional[float]:
    """
    Fetch historical close price for a symbol on or before as_of_date.
    as_of_date: date-like (date, datetime, or str YYYY-MM-DD).
    Returns price or None on failure.
    """
    from datetime import datetime, timedelta
    nse_sym = _symbol_to_nse(symbol)
    if not nse_sym:
        return None
    ticker_str = f"{nse_sym}.NS"
    try:
        if not _HAS_YF:
            return None
        if hasattr(as_of_date, "year"):
            d = as_of_date
        else:
            d = datetime.strptime(str(as_of_date)[:10], "%Y-%m-%d").date()
        if hasattr(d, "year"):
            end = datetime(d.year, d.month, d.day)
        else:
            end = d
        start = end - timedelta(days=60)
        t = yf.Ticker(ticker_str)
        hist = t.history(start=start, end=end, auto_adjust=True)
        if hist is None or hist.empty:
            return None
        close = hist["Close"].iloc[-1]
        if close is None or (isinstance(close, float) and (close <= 0 or close != close)):
            return None
        return round(float(close), 2)
    except Exception:
        return None


def fetch_historical_close_bulk(symbols: list[str], as_of_date) -> dict[str, Optional[float]]:
    """Historical close for multiple symbols on or before as_of_date. Returns dict symbol -> price or None."""
    result: dict[str, Optional[float]] = {}
    for sym in symbols:
        if not str(sym).strip():
            continue
        key = str(sym).strip().upper()
        if key not in result:
            result[key] = fetch_historical_close(sym, as_of_date)
    return result
