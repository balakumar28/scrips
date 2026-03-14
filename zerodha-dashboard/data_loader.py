"""
Load and normalize Zerodha tradebook CSV files. Handles multiple files,
column name variants, encoding, and deduplication by trade ID.
"""

from __future__ import annotations

import io
import re
from typing import Optional

import pandas as pd

# Canonical column names used internally
REQUIRED_COLUMNS = {"trading_symbol", "trade_time", "transaction_type", "quantity", "price"}
OPTIONAL_COLUMNS = {"order_no", "trade_no", "product", "segment", "trade_date", "order_time"}

# Map common Zerodha CSV header variants to canonical names (case-insensitive match)
COLUMN_ALIASES = {
    "order no.": "order_no",
    "order_no": "order_no",
    "order number": "order_no",
    "trade no": "trade_no",
    "trade no.": "trade_no",
    "trade_no": "trade_no",
    "trade_id": "trade_no",
    "trade number": "trade_no",
    "trade id": "trade_no",
    "order_id": "order_no",
    "order no": "order_no",
    "trading symbol": "trading_symbol",
    "trading symbol.": "trading_symbol",
    "symbol": "trading_symbol",
    "tradingsymbol": "trading_symbol",
    "security/contract description": "trading_symbol",
    "security/contract description.": "trading_symbol",
    "contract description": "trading_symbol",
    "instrument": "trading_symbol",
    "trade time": "trade_time",
    "trade time.": "trade_time",
    "trade_time": "trade_time",
    "order execution time": "order_time",
    "order time": "order_time",
    "order time.": "order_time",
    "date": "trade_time",
    "trade date": "trade_date",
    "trade date.": "trade_date",
    "execution time": "trade_time",
    "execution time.": "trade_time",
    "time": "trade_time",
    "date and time": "trade_time",
    "order date": "trade_time",
    "buy/sell": "transaction_type",
    "buy/sell.": "transaction_type",
    "transaction type": "transaction_type",
    "transaction_type": "transaction_type",
    "type": "transaction_type",
    "b/s": "transaction_type",
    "b/s.": "transaction_type",
    "side": "transaction_type",
    "buy or sell": "transaction_type",
    "order type": "transaction_type",
    "order type.": "transaction_type",
    "trade_type": "transaction_type",
    "trade type": "transaction_type",
    "trxn type": "transaction_type",
    "transaction": "transaction_type",
    "quantity": "quantity",
    "qty": "quantity",
    "trade price per unit (rs)": "price",
    "trade price per unit (rs.)": "price",
    "trade price per unit (rs).": "price",
    "price": "price",
    "trade price": "price",
    "net rate per unit (rs)": "price",
    "net rate per unit (rs.)": "price",
    "net rate per unit (rs).": "price",
    "gross rate/trade price per unit": "price",
    "gross rate per unit (rs)": "price",
    "rate": "price",
    "product": "product",
    "product type": "product",
    "product_type": "product",
    "segment": "segment",
    "segment.": "segment",
}


def _normalize_header(name: str) -> str:
    """Normalize column name: strip BOM, strip, lower, collapse spaces, strip trailing dots."""
    if not isinstance(name, str):
        return ""
    s = str(name).strip().lower()
    if s.startswith("\ufeff"):
        s = s[1:].strip()
    s = re.sub(r"\s+", " ", s).strip()
    s = s.rstrip(".")
    return s


def _map_columns(df: pd.DataFrame) -> pd.DataFrame:
    """
    Map DataFrame columns from Zerodha variants to canonical names.
    Returns a new DataFrame with only mapped columns; unmapped columns dropped.
    """
    result = {}
    for col in df.columns:
        normalized = _normalize_header(col)
        canonical = COLUMN_ALIASES.get(normalized)
        if canonical:
            result[col] = canonical
    return df.rename(columns=result)


def _parse_quantity(val) -> Optional[float]:
    """Parse quantity: handle commas, strip symbols; return None if invalid."""
    if pd.isna(val):
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        return v if v > 0 else None
    s = str(val).strip().replace(",", "")
    s = re.sub(r"[^\d.\-]", "", s)
    try:
        v = float(s)
        return v if v > 0 else None
    except ValueError:
        return None


def _parse_price(val) -> Optional[float]:
    """Parse price: strip currency symbols and commas; return None if invalid."""
    if pd.isna(val):
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        return v if v >= 0 else None
    s = str(val).strip().replace(",", "")
    s = re.sub(r"[^\d.\-]", "", s)
    try:
        v = float(s)
        return v if v >= 0 else None
    except ValueError:
        return None


def _parse_trade_time(val) -> Optional[pd.Timestamp]:
    """Parse trade time; support DD-MM-YYYY HH:MM:SS, YYYY-MM-DD, etc."""
    if pd.isna(val):
        return None
    if isinstance(val, pd.Timestamp):
        return val
    s = str(val).strip()
    if not s:
        return None
    formats = [
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d-%m-%Y",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y",
    ]
    for fmt in formats:
        try:
            return pd.to_datetime(s, format=fmt)
        except (ValueError, TypeError):
            continue
    try:
        return pd.to_datetime(s)
    except (ValueError, TypeError):
        return None


def _normalize_transaction_type(val) -> Optional[str]:
    """Normalize Buy/Sell to BUY or SELL."""
    if pd.isna(val):
        return None
    s = str(val).strip().upper()
    if s in ("BUY", "B"):
        return "BUY"
    if s in ("SELL", "S"):
        return "SELL"
    return None


def _read_csv_bytes(data: bytes, filename: str = "") -> pd.DataFrame:
    """Read CSV from bytes; try UTF-8 then Latin-1/CP1252."""
    for encoding in ("utf-8", "utf-8-sig", "latin-1", "cp1252"):
        try:
            return pd.read_csv(
                io.BytesIO(data),
                encoding=encoding,
                skipinitialspace=True,
                dtype=str,
                on_bad_lines="skip",
            )
        except (UnicodeDecodeError, Exception):
            continue
    raise ValueError(f"Could not decode CSV {filename or 'file'} with supported encodings.")


def load_and_normalize_single(data: bytes, filename: str = "") -> pd.DataFrame:
    """
    Load one CSV (bytes), normalize columns, and clean rows.
    Drops rows with missing critical fields or invalid numerics.
    Returns DataFrame with canonical columns only.
    """
    df = _read_csv_bytes(data, filename)
    if df.empty:
        return pd.DataFrame()

    df = _map_columns(df)

    # If we have both trade_date and trade_time, combine into trade_time; else use trade_date as trade_time if needed
    if "trade_date" in df.columns and "trade_time" in df.columns:
        combined = df["trade_date"].astype(str).str.strip() + " " + df["trade_time"].astype(str).str.strip()
        df["trade_time"] = pd.to_datetime(combined, errors="coerce")
        df = df.drop(columns=["trade_date"])
    elif "trade_date" in df.columns and "trade_time" not in df.columns:
        df["trade_time"] = df["trade_date"]
        df = df.drop(columns=["trade_date"])
    elif "trade_time" not in df.columns and "order_time" in df.columns:
        df["trade_time"] = df["order_time"]
        df = df.drop(columns=["order_time"], errors="ignore")

    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        seen = list(df.columns)
        raise ValueError(
            f"CSV {filename or 'file'} is missing required columns: {sorted(missing)}. "
            "Expected at least: trading symbol, trade time (or trade date / order time), buy/sell (or b/s / side), quantity, price (or variants). "
            f"Columns found in file: {seen}."
        )

    # Keep only canonical columns we use
    cols = [c for c in list(OPTIONAL_COLUMNS) + list(REQUIRED_COLUMNS) if c in df.columns]
    df = df[cols].copy()

    # Parse and validate rows
    df["quantity"] = df["quantity"].apply(_parse_quantity)
    df["price"] = df["price"].apply(_parse_price)
    df["trade_time"] = df["trade_time"].apply(_parse_trade_time)
    df["transaction_type"] = df["transaction_type"].apply(_normalize_transaction_type)

    # Drop rows with any critical field missing/invalid
    df = df.dropna(subset=["quantity", "price", "trade_time", "transaction_type"])
    df["quantity"] = df["quantity"].astype(float)
    df["price"] = df["price"].astype(float)

    # Normalize symbol: strip, uppercase for consistency (NSE style)
    df["trading_symbol"] = df["trading_symbol"].astype(str).str.strip().str.upper()
    df = df[df["trading_symbol"].str.len() > 0]

    return df.reset_index(drop=True)


def deduplicate_trades(df: pd.DataFrame) -> pd.DataFrame:
    """
    Deduplicate by trade_no if present; else by composite key.
    Returns dataframe sorted by trade_time.
    """
    if df.empty:
        return df

    if "trade_no" in df.columns and df["trade_no"].notna().any():
        key = "trade_no"
        df = df.dropna(subset=["trade_no"])
        df = df.drop_duplicates(subset=[key], keep="first")
    else:
        # Composite key
        for c in ["order_no", "trade_time", "trading_symbol", "quantity", "price", "transaction_type"]:
            if c not in df.columns:
                df[c] = ""
        df["_composite_key"] = (
            df["order_no"].astype(str) + "|"
            + df["trade_time"].astype(str) + "|"
            + df["trading_symbol"].astype(str) + "|"
            + df["quantity"].astype(str) + "|"
            + df["price"].astype(str) + "|"
            + df["transaction_type"].astype(str)
        )
        df = df.drop_duplicates(subset=["_composite_key"], keep="first")
        df = df.drop(columns=["_composite_key"], errors="ignore")

    df = df.sort_values("trade_time").reset_index(drop=True)
    return df


def load_tradebook_files(files: list[tuple[str, bytes]]) -> pd.DataFrame:
    """
    Load multiple Zerodha tradebook CSV files, normalize, merge, and deduplicate.
    files: list of (filename, file_bytes).
    Returns single DataFrame with canonical columns, sorted by trade_time.
    """
    if not files:
        return pd.DataFrame()

    frames = []
    for filename, data in files:
        if not data or len(data) == 0:
            continue
        try:
            df = load_and_normalize_single(data, filename)
            if not df.empty:
                frames.append(df)
        except Exception as e:
            raise ValueError(f"Error loading {filename}: {e}") from e

    if not frames:
        return pd.DataFrame()

    merged = pd.concat(frames, ignore_index=True)
    return deduplicate_trades(merged)
