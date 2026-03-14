# Zerodha Trade Analysis Dashboard

A Streamlit dashboard to analyse investment and historical trade data from Zerodha tradebook CSV exports.

## Features

- **Multiple files**: Upload several Zerodha tradebook CSVs; trades are merged and deduplicated by Trade ID (or composite key if Trade ID is missing).
- **Tab 1 — Open positions**: Shows current long positions with quantity, average cost, cost value, last traded price (LTP), current value, and unrealized P&L. LTP is fetched from a free internet source; if unavailable, "NA" is shown. Use "Refresh LTP" to re-fetch.
- **Tab 2 — Performance analysis**: Realized P&L using FIFO matching, with an option to **include** or **skip intraday trades**. Summary shows total realized P&L, closed trade count, and P&L by symbol.

## Setup

1. Create a virtual environment (recommended) and activate it.
2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Run the app:

   ```bash
   streamlit run app.py
   ```

4. Open the URL shown in the terminal (usually http://localhost:8501).

## Exporting from Zerodha

1. Log in to [Zerodha Console](https://console.zerodha.com).
2. Go to **Reports → Tradebook**.
3. Select your date range and segment (Equity, F&O, etc.).
4. Click **Download CSV** (or "Download XLSX | CSV" and choose CSV).
5. **Keep the file as CSV**; do not convert to Excel, to avoid formatting issues.

Upload one or more of these CSV files in the sidebar of the dashboard.

## Tabs and options

- **Open positions**: Only symbols with net long quantity (buys minus sells) are listed. LTP is fetched via yfinance (NSE). When LTP cannot be retrieved (e.g. symbol not found, rate limit, market closed), the dashboard shows "NA" for LTP, current value, and unrealized P&L.
- **Performance analysis**: Realized P&L is computed by matching each sell to prior buys (FIFO). Use **Include intraday trades** to count all closed trades, or **Skip intraday trades** to exclude intraday ones (MIS product or same-day buy/sell). The summary and by-symbol table respect this toggle.

## Project structure

- `app.py` — Streamlit entrypoint (upload, tabs, session state).
- `data_loader.py` — CSV load, column normalization, deduplication.
- `positions.py` — Open position and cost basis computation.
- `performance.py` — Realized P&L and intraday detection.
- `ltp_fetcher.py` — LTP from free source (yfinance) with NA on failure.

No database or user accounts; all state is in-memory for the session.
