# S&P 500 Stock Screener

A Python-based stock screener using yfinance to find breakout stocks from the S&P 500.

## Features

- Fetches real-time data from Yahoo Finance
- Screens S&P 500 stocks using a 3-stage filter
- Calculates technical indicators (RSI, ATR, Bollinger Bands, MACD, Stochastic)
- Generates buy/sell signals based on indicator scoring
- Emails results to your specified recipients

## Requirements

- Python 3.9+
- See `requirements.txt`

## Installation

```bash
pip install -r requirements.txt
```

## Configuration

Edit the `.env` file with your email settings:

```bash
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
EMAIL_USER=your_email@gmail.com
EMAIL_PASSWORD=your_app_password
RECIPIENT_EMAILS=email1@gmail.com,email2@gmail.com
```

For Gmail, use an [App Password](https://support.google.com/accounts/answer/185833).

## Screening Criteria

### Stage 1: Trend Filter (3 Months)
- 3-month return ≥ 20%
- Price above 200-day Moving Average

### Stage 2: Setup Filter (30 Days)
- Price range within 30% for last 30 days

### Stage 3: Breakout Trigger
- Price at or above 30-day high (breakout)
- Today's volume ≥ 100% of 20-day average

### Buy Signal Scoring

| Indicator | Signal | Points |
|-----------|-------|--------|
| RSI < 45 | Oversold | +1 |
| RSI > 75 | Overbought | -1 |
| RSI > 85 | Very overbought | -2 |
| MACD > Signal | Bullish | +2 |
| MACD < Signal - 0.5 | Bearish | -1 |
| Stochastic > 80 | Strong | +1 |
| Stochastic < 20 | Oversold | +1 |
| Stochastic < 40 | Weak | -1 |
| Price > BB Upper | Extended | -1 |
| Price near BB Upper | Good momentum | +1 |

### Signal Interpretation

| Signal | Meaning |
|--------|---------|
| STRONG BUY | Strong momentum breakout, good for 2-week swing |
| BUY | Good momentum, still room to run |
| HOLD | Neutral, watch for signals |
| SELL | Weakening momentum |
| STRONG SELL | Avoid |

## Running

```bash
python screener.py
```

## Adjusting Criteria

Edit these values in `screener.py`:

```python
STAGE1_MONTHS = 3          # 3-month lookback
STAGE2_DAYS = 30           # 30-day range
VOLUME_SURGE_MULT = 1.0     # 100% of 20-day avg
RANGE_TOLERANCE = 0.30     # 30% max range
```

## Output

The screener outputs:
1. Console table with signals sorted by STRONG BUY → BUY → HOLD → SELL → STRONG SELL
2. Email report (if configured)

## Sample Output

```
+----------+---------+--------------+-------------+------------+------------+------------+
| Ticker   | Price    | 3M Return%   | Vol Surge   | Signal     | Earnings   | Ex-Div     |
+==========+==========+==============+=============+============+============+============+
| CIEN     | $507.43  | 110.37%      | 0.6x      | STRONG BUY | 2026-06-04 | N/A        |
+----------+---------+--------------+-------------+------------+------------+------------+
| AMD      | $278.39  | 20.04%       | 1.0x      | STRONG BUY | 2026-05-05 | N/A        |
+----------+---------+--------------+-------------+------------+------------+------------+
| DELL    | $196.55  | 76.96%       | 0.7x      | BUY       | 2026-05-28 | 2026-04-20 |
+----------+---------+--------------+-------------+------------+------------+------------+
```

## Notes

- For 2-week swing trades, look for STRONG BUY and BUY signals
- Check earnings dates - avoid stocks with earnings within 1 week
- Ex-dividend dates in the past are N/A

## License

MIT