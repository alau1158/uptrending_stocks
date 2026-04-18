# Stock Screener Agent Notes

## Quick Start
```bash
cd /home/alau/uptrend_stocks
rm -f screener_cache.db  # Clear cache on fresh runs
/home/alau/swingtrading/venv/bin/python screener.py
```

## Key Files
- `screener.py` - Main script
- `.env` - Email credentials (not committed)
- `screener_cache.db` - SQLite cache (auto-created)

## Important Context

### yfinance Quirks
- Data has timezone: always use `.index.tz_convert(None)` before comparison
- Cache stores dates as strings: parse back with `pd.to_datetime(df.index)` when reading
- "Too Many Requests" - rate limited; add retry logic or delay

### Python Environment
- Uses `/home/alau/swingtrading/venv/bin/python`, NOT system python
- Dependencies in `requirements.txt` already installed in venv

### Email Config
- SMTP_SERVER, SMTP_PORT (587), EMAIL_USER, EMAIL_PASSWORD
- RECIPIENT_EMAILS supports comma-separated: `a@b.com,c@d.com`
- For Gmail, use App Password (not regular password)

### Buy Signal Logic
Located in `calculate_buy_signal()` - scoring uses RSI, MACD, Stochastic, Bollinger Bands
- Sort order: STRONG BUY → BUY → HOLD → SELL → STRONG SELL

### Common Bugs
- Tab autocomplete in bash drops you in different directory - use `workdir` param instead
- pandas DatetimeIndex comparison fails with mixed tz-aware/naive - always remove tz first

### Data Sources
- S&P 500 tickers: Wikipedia `List_of_S%26P_500_companies` with User-Agent header
- Stock data: yfinance `.history(period='220d', auto_adjust=False)`
- Earnings/ex-dividend: `stock.calendar` (not `stock.info`)