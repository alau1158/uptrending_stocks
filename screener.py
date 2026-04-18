import os
import sys
import math
import smtplib
import logging
import sqlite3
import warnings
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, timedelta
from typing import Optional

import dotenv
import requests
import yfinance as yf
import pandas as pd
import numpy as np
from tabulate import tabulate

warnings.filterwarnings('ignore')

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

CACHE_DB = 'screener_cache.db'
DEFAULT_DAYS_TO_GET = 220
STAGE1_MONTHS = 3
STAGE2_DAYS = 30
STAGE3_LOOKBACK = 20
VOLUME_SURGE_MULT = 1.0
RANGE_TOLERANCE = 0.30

def load_env():
    dotenv.load_dotenv()
    return {
        'smtp_server': os.getenv('SMTP_SERVER'),
        'smtp_port': int(os.getenv('SMTP_PORT', 587)),
        'email_user': os.getenv('EMAIL_USER'),
        'email_password': os.getenv('EMAIL_PASSWORD'),
        'recipients': os.getenv('RECIPIENT_EMAILS', '').replace('\n', ',').split(',')
    }

def init_db():
    conn = sqlite3.connect(CACHE_DB)
    conn.execute('''
        CREATE TABLE IF NOT EXISTS stock_cache (
            ticker TEXT PRIMARY KEY,
            data_json TEXT,
            updated_at TEXT
        )
    ''')
    conn.commit()
    return conn

def get_cached_data(ticker: str, conn: sqlite3.Connection) -> Optional[dict]:
    cursor = conn.execute(
        'SELECT data_json FROM stock_cache WHERE ticker = ?',
        (ticker,)
    )
    row = cursor.fetchone()
    if row:
        df = pd.read_json(row[0])
        df.index = pd.to_datetime(df.index)
        return df
    return None

def cache_data(ticker: str, data: pd.DataFrame, conn: sqlite3.Connection):
    from datetime import datetime
    data_copy = data.copy()
    data_copy.index = data_copy.index.astype(str)
    conn.execute(
        'INSERT OR REPLACE INTO stock_cache (ticker, data_json, updated_at) VALUES (?, ?, ?)',
        (ticker, data_copy.to_json(), datetime.now().isoformat())
    )
    conn.commit()

def get_sp500_tickers() -> list:
    url = 'https://en.wikipedia.org/wiki/List_of_S%26P_500_companies'
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    try:
        resp = requests.get(url, headers=headers, timeout=30)
        resp.raise_for_status()
        tables = pd.read_html(resp.text)
        df = tables[0]
        tickers = df['Symbol'].tolist()
        tickers = [t.replace('.', '-') for t in tickers if pd.notna(t)]
        logger.info(f'Fetched {len(tickers)} S&P 500 tickers')
        return tickers
    except Exception as e:
        logger.error(f'Failed to fetch S&P 500 tickers: {e}')
        sys.exit(1)

def calculate_sma(prices: pd.Series, period: int) -> float:
    if len(prices) < period:
        return np.nan
    return prices.iloc[-period:].mean()

def calculate_rsi(prices: pd.Series, period: int = 14) -> float:
    if len(prices) < period + 1:
        return np.nan
    delta = prices.diff()
    delta = delta.dropna()
    if delta.empty:
        return np.nan
    gains = delta.where(delta > 0, 0.0)
    losses = (-delta).where(delta < 0, 0.0)
    avg_gain = gains.mean()
    avg_loss = losses.mean()
    if avg_loss == 0:
        return 50.0
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    rsi = max(0, min(100, rsi))
    return round(rsi, 2)

def calculate_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> float:
    if len(close) < period + 1:
        return np.nan
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.iloc[-period:].mean()
    return round(atr, 2)

def calculate_bollinger_bands(prices: pd.Series, period: int = 20) -> dict:
    if len(prices) < period:
        return {'upper': np.nan, 'middle': np.nan, 'lower': np.nan}
    sma = prices.iloc[-period:].mean()
    std = prices.iloc[-period:].std()
    upper = sma + (2 * std)
    lower = sma - (2 * std)
    return {'upper': round(upper, 2), 'middle': round(sma, 2), 'lower': round(lower, 2)}

def calculate_macd(prices: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> dict:
    if len(prices) < slow + signal:
        return {'macd': np.nan, 'signal': np.nan, 'histogram': np.nan}
    ema_fast = prices.ewm(span=fast, adjust=False).mean()
    ema_slow = prices.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line
    return {
        'macd': round(macd_line.iloc[-1], 2),
        'signal': round(signal_line.iloc[-1], 2),
        'histogram': round(histogram.iloc[-1], 2)
    }

def calculate_stochastic(high: pd.Series, low: pd.Series, close: pd.Series, k_period: int = 14, d_period: int = 3) -> dict:
    if len(close) < k_period:
        return {'k': np.nan, 'd': np.nan}
    lowest_low = low.rolling(window=k_period).min()
    highest_high = high.rolling(window=k_period).max()
    k = 100 * ((close - lowest_low) / (highest_high - lowest_low))
    d = k.rolling(window=d_period).mean()
    return {'k': round(k.iloc[-1], 2), 'd': round(d.iloc[-1], 2)}

def calculate_buy_signal(rsi: float, macd: float, macd_signal: float, stoch_k: float, stoch_d: float, price: float, bb_upper: float, bb_lower: float) -> str:
    score = 0

    if not (np.isnan(rsi) or np.isnan(macd) or np.isnan(stoch_k) or np.isnan(stoch_d) or np.isnan(bb_upper) or np.isnan(bb_lower)):
        if rsi < 30:
            score += 2
        elif rsi < 45:
            score += 1
        elif rsi > 75:
            score -= 1
        elif rsi > 85:
            score -= 2

        if macd > macd_signal:
            score += 2
        elif macd < macd_signal - 0.5:
            score -= 1

        if stoch_k > 80:
            score += 1
        elif stoch_k < 20:
            score += 1
        elif stoch_k > 60:
            score += 1
        elif stoch_k < 40:
            score -= 1

        if price > bb_upper:
            score -= 1
        elif price > bb_upper * 0.95:
            score += 1

    if score >= 4:
        return "STRONG BUY"
    elif score >= 2:
        return "BUY"
    elif score >= 0:
        return "HOLD"
    elif score >= -2:
        return "SELL"
    else:
        return "STRONG SELL"

def get_stock_data(ticker: str, conn: sqlite3.Connection, retry_count: int = 0) -> Optional[dict]:
    max_retries = 2

    try:
        stock = yf.Ticker(ticker)
        hist = stock.history(period=f'{DEFAULT_DAYS_TO_GET}d', auto_adjust=False)
        if hist.empty:
            return None
        info = stock.info
        try:
            calendar = stock.calendar
        except:
            calendar = None
        return {'history': hist, 'info': info, 'calendar': calendar, 'ticker_obj': stock}
    except Exception as e:
        if 'Too Many Requests' in str(e) and retry_count < max_retries:
            import time
            time.sleep(2 ** retry_count)
            return get_stock_data(ticker, conn, retry_count + 1)
        logger.debug(f'Failed to get data for {ticker}: {e}')
        return None

def get_earnings_date(calendar: dict) -> str:
    if not calendar:
        return 'N/A'
    dates = calendar.get('Earnings Date', [])
    if dates:
        return str(dates[0])
    return 'N/A'

def get_ex_dividend(calendar: dict) -> str:
    if not calendar:
        return 'N/A'
    ex_div = calendar.get('Ex-Dividend Date', None)
    if ex_div:
        return str(ex_div)
    return 'N/A'

def analyze_stock(ticker: str, data: dict) -> Optional[dict]:
    hist = data['history']
    if hist.empty or len(hist) < 200:
        return None

    try:
        hist_index = hist.index.tz_convert(None)
    except:
        hist_index = hist.index
    hist_clean = hist.copy()
    hist_clean.index = hist_index

    end_date = hist_clean.index[-1]
    start_3m = end_date - timedelta(days=int(STAGE1_MONTHS * 30))
    start_30d = end_date - timedelta(days=STAGE2_DAYS + 10)

    hist_3m = hist_clean[hist_clean.index >= start_3m]
    hist_30d = hist_clean[hist_clean.index >= start_30d]

    if len(hist_3m) < 20 or len(hist_30d) < 20:
        return None

    current_price = hist_clean['Close'].iloc[-1]
    price_3m_ago = hist_3m['Close'].iloc[0]
    return_3m = (current_price / price_3m_ago - 1) * 100

    sma_200 = calculate_sma(hist_clean['Close'], 200)
    above_200 = not pd.isna(sma_200) and current_price > sma_200

    if return_3m < 20 or not above_200:
        return None

    prices_30d = hist_30d['Close']
    high_30d = prices_30d.max()
    low_30d = prices_30d.min()
    range_pct = (high_30d - low_30d) / high_30d

    if range_pct > RANGE_TOLERANCE:
        return None

    resistance = high_30d
    breakout = current_price >= resistance

    vol_20d_avg = hist_clean['Volume'].iloc[-STAGE3_LOOKBACK:].mean()
    today_volume = hist_clean['Volume'].iloc[-1]
    volume_surge_ratio = today_volume / vol_20d_avg
    volume_surge = today_volume >= (vol_20d_avg * VOLUME_SURGE_MULT)

    if not breakout or not volume_surge:
        return None

    high_prices = hist_clean['High'].iloc[-60:]
    low_prices = hist_clean['Low'].iloc[-60:]
    close_prices = hist_clean['Close'].iloc[-60:]

    rsi = calculate_rsi(close_prices)
    atr = calculate_atr(high_prices, low_prices, close_prices)
    bollinger = calculate_bollinger_bands(close_prices)
    macd = calculate_macd(close_prices)
    stochastic = calculate_stochastic(high_prices, low_prices, close_prices)

    buy_signal = calculate_buy_signal(
        rsi, macd['macd'], macd['signal'],
        stochastic['k'], stochastic['d'],
        current_price, bollinger['upper'], bollinger['lower']
    )

    calendar = data.get('calendar')
    earnings_date = get_earnings_date(calendar)
    ex_div = get_ex_dividend(calendar)

    return {
        'ticker': ticker,
        'price': round(current_price, 2),
        'return_3m': round(return_3m, 2),
        'volume_surge': round(today_volume / vol_20d_avg, 2),
        'atr': atr,
        'signal': buy_signal,
        'earnings_date': earnings_date,
        'ex_dividend': ex_div
    }

def send_email(config: dict, report: str, subject: str = 'Stock Screener Report'):
    if not config['email_user'] or not config['email_password']:
        logger.warning('Email not configured, skipping send')
        return False

    msg = MIMEMultipart()
    msg['From'] = config['email_user']
    msg['To'] = ', '.join(config['recipients'])
    msg['Subject'] = subject

    body = f'''
<html>
<head>
    <style>
        body {{ font-family: Arial, sans-serif; }}
        table {{ border-collapse: collapse; width: 100%; }}
        th, td {{ border: 1px solid #ddd; padding: 8px; text-align: left; }}
        th {{ background-color: #4CAF50; color: white; }}
        tr:nth-child(even) {{ background-color: #f2f2f2; }}
    </style>
</head>
<body>
    <h2>Stock Screener Report</h2>
    <p>Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
    {report}
</body>
</html>
'''
    msg.attach(MIMEText(body, 'html'))

    try:
        server = smtplib.SMTP(config['smtp_server'], config['smtp_port'])
        server.starttls()
        server.login(config['email_user'], config['email_password'])
        server.sendmail(config['email_user'], config['recipients'], msg.as_string())
        server.quit()
        logger.info(f'Email sent to {len(config["recipients"])} recipients')
        return True
    except Exception as e:
        logger.error(f'Failed to send email: {e}')
        return False

def run_screener():
    logger.info('Starting stock screener...')
    config = load_env()
    conn = init_db()

    tickers = get_sp500_tickers()
    logger.info(f'Screening {len(tickers)} stocks...')

    failed_tickers = []
    stage1_passed = 0
    stage2_passed = 0
    results = []

    for i, ticker in enumerate(tickers):
        if (i + 1) % 50 == 0:
            logger.info(f'Progress: {i+1}/{len(tickers)} (stage1: {stage1_passed}, stage2: {stage2_passed}, results: {len(results)})')

        try:
            data = get_stock_data(ticker, conn)
            if not data:
                failed_tickers.append(ticker)
                continue

            result = analyze_stock(ticker, data)
            if result:
                stage1_passed += 1
                results.append(result)
                logger.info(f'FOUND: {ticker} - 3m return: {result["return_3m"]}%')
        except Exception as e:
            logger.debug(f'Error processing {ticker}: {e}')
            failed_tickers.append(ticker)

    logger.info(f'Screening complete. Results: {len(results)} stocks')
    logger.info(f'Stage summary: Stage1={stage1_passed}, Stage2={stage2_passed}')
    if failed_tickers:
        logger.info(f'Failed/skipped: {len(failed_tickers)}')

    if not results:
        report_html = '<p>No stocks passed all screening criteria.</p>'
        send_email(config, report_html, 'Stock Screener Report - No Results')
        print('No stocks found matching all criteria.')
        conn.close()
        return

    df = pd.DataFrame(results)
    signal_order = {"STRONG BUY": 0, "BUY": 1, "HOLD": 2, "SELL": 3, "STRONG SELL": 4}
    df['signal_order'] = df['signal'].map(signal_order)
    df = df.sort_values(['signal_order', 'return_3m'], ascending=[True, False])
    df = df.drop('signal_order', axis=1)

    headers = ['Ticker', 'Price', '3M Return%', 'Vol Surge', 'ATR', 'Signal', 'Earnings', 'Ex-Div']
    table_data = [
        [
            r['ticker'],
            f"${r['price']}",
            f"{r['return_3m']}%",
            f"{r['volume_surge']:.1f}x",
            f"${r['atr']}",
            r['signal'],
            r['earnings_date'],
            r['ex_dividend']
        ] for r in df.to_dict('records')
    ]

    report_html = tabulate(table_data, headers=headers, tablefmt='html')
    report_text = tabulate(table_data, headers=headers, tablefmt='grid')

    print(report_text)

    send_email(config, report_html, f'Stock Screener Report - {len(results)} Stocks')

    conn.close()
    logger.info('Done.')

if __name__ == '__main__':
    run_screener()