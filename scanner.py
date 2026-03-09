"""
scanner.py — Signal Generation Engine
Strategy: RSI(2) Mean Reversion on S&P500/NASDAQ100
Run after US market close (≥21:00 JST). Zero cost, zero daytime commitment.
"""

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import requests
import os

# ── Config ──────────────────────────────────────────────────────────────────
DISCORD_WEBHOOK = os.getenv("DISCORD_WEBHOOK", "")
LINE_TOKEN      = os.getenv("LINE_CHANNEL_TOKEN", "")
LINE_USER_ID    = os.getenv("LINE_USER_ID", "")

# Strategy parameters (tuned via backtest.py)
RSI2_ENTRY      = 10      # RSI(2) below this → oversold signal
RSI2_EXIT       = 65      # RSI(2) above this → exit signal
SMA200_FILTER   = True    # Only trade stocks above 200-day SMA
VOL_FILTER      = 1.2     # Require volume > 1.2× 20-day avg
MAX_DROP_PCT    = 0.08    # Ignore stocks down >8% today (falling knife)
TOP_N           = 5       # Number of signals to send
HOLD_DAYS       = 3       # Max holding period

# ── Universe ────────────────────────────────────────────────────────────────
def get_universe() -> list[str]:
    """Fetch S&P500 + NASDAQ100 tickers from Wikipedia (free)."""
    sp500 = pd.read_html(
        "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
    )[0]["Symbol"].tolist()

    ndx100 = pd.read_html(
        "https://en.wikipedia.org/wiki/Nasdaq-100"
    )[3]["Ticker"].tolist()

    tickers = list(set(sp500 + ndx100))
    # Remove known-bad formats
    return [t.replace(".", "-") for t in tickers if len(t) <= 5]


# ── Indicators ───────────────────────────────────────────────────────────────
def rsi(series: pd.Series, period: int) -> pd.Series:
    delta = series.diff()
    gain  = delta.clip(lower=0).ewm(com=period - 1, adjust=False).mean()
    loss  = (-delta.clip(upper=0)).ewm(com=period - 1, adjust=False).mean()
    return 100 - (100 / (1 + gain / loss.replace(0, np.nan)))


def score_ticker(df: pd.DataFrame) -> float | None:
    """
    Compute signal score for a single ticker's OHLCV dataframe.
    Returns a score (higher = stronger buy signal) or None if no signal.
    """
    if len(df) < 210:
        return None

    close  = df["Close"]
    volume = df["Volume"]

    rsi2   = rsi(close, 2).iloc[-1]
    rsi14  = rsi(close, 14).iloc[-1]
    sma200 = close.rolling(200).mean().iloc[-1]
    sma20  = close.rolling(20).mean().iloc[-1]
    vol20  = volume.rolling(20).mean().iloc[-1]

    today_ret = (close.iloc[-1] / close.iloc[-2]) - 1

    # ── Hard filters ────────────────────────────────────────────
    if rsi2 > RSI2_ENTRY:
        return None
    if SMA200_FILTER and close.iloc[-1] < sma200:
        return None                    # Avoid long-term downtrends
    if volume.iloc[-1] < vol20 * VOL_FILTER:
        return None                    # Need volume confirmation
    if today_ret < -MAX_DROP_PCT:
        return None                    # Falling knife filter

    # ── Score: lower RSI(2) + closer to SMA200 = better ────────
    distance_from_sma = (close.iloc[-1] - sma20) / sma20  # negative = oversold
    score = (RSI2_ENTRY - rsi2) - distance_from_sma * 100
    return round(score, 2)


# ── Main Scanner ─────────────────────────────────────────────────────────────
def run_scan() -> pd.DataFrame:
    print(f"[{datetime.now():%Y-%m-%d %H:%M}] Fetching universe...")
    tickers = get_universe()
    print(f"  Universe: {len(tickers)} tickers")

    end   = datetime.today()
    start = end - timedelta(days=400)

    signals = []
    batch_size = 50

    for i in range(0, len(tickers), batch_size):
        batch = tickers[i:i + batch_size]
        try:
            raw = yf.download(
                batch, start=start, end=end,
                group_by="ticker", auto_adjust=True,
                progress=False, threads=True
            )
        except Exception:
            continue

        for ticker in batch:
            try:
                if len(batch) == 1:
                    df = raw
                else:
                    df = raw[ticker].dropna()

                score = score_ticker(df)
                if score is not None:
                    last   = df["Close"].iloc[-1]
                    rsi2v  = round(rsi(df["Close"], 2).iloc[-1], 1)
                    rsi14v = round(rsi(df["Close"], 14).iloc[-1], 1)
                    signals.append({
                        "ticker":  ticker,
                        "close":   round(last, 2),
                        "rsi2":    rsi2v,
                        "rsi14":   rsi14v,
                        "score":   score,
                        "entry":   "Next Open",
                        "stop":    round(last * 0.97, 2),   # -3% stop
                        "target":  round(last * 1.03, 2),   # +3% target
                    })
            except Exception:
                continue

        print(f"  Scanned {min(i + batch_size, len(tickers))}/{len(tickers)}...", end="\r")

    print()
    result = (
        pd.DataFrame(signals)
        .sort_values("score", ascending=False)
        .head(TOP_N)
        .reset_index(drop=True)
    )
    return result


# ── Notification ──────────────────────────────────────────────────────────────
def format_message(signals: pd.DataFrame) -> str:
    date_str = datetime.now().strftime("%Y-%m-%d")
    lines = [f"📊 **Quant Scanner — {date_str}**", ""]

    if signals.empty:
        return "📊 No signals today. Conditions not met."

    for _, row in signals.iterrows():
        lines += [
            f"**{row['ticker']}** @ ${row['close']}",
            f"  → Entry: {row['entry']} | Stop: ${row['stop']} | Target: ${row['target']}",
            f"  → RSI(2): {row['rsi2']} | RSI(14): {row['rsi14']} | Score: {row['score']}",
            "",
        ]

    lines += [
        "---",
        f"Strategy: RSI(2) Mean Reversion | Hold ≤{HOLD_DAYS}d",
        "⚠️ Not financial advice. Use at your own risk.",
    ]
    return "\n".join(lines)


def notify_discord(message: str) -> None:
    if not DISCORD_WEBHOOK:
        print("[Discord] DISCORD_WEBHOOK not set, skipping.")
        return
    resp = requests.post(DISCORD_WEBHOOK, json={"content": message}, timeout=10)
    print(f"[Discord] status={resp.status_code}")


def notify_line(message: str) -> None:
    if not LINE_TOKEN or not LINE_USER_ID:
        print("[LINE] Credentials not set, skipping.")
        return
    headers = {
        "Authorization": f"Bearer {LINE_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "to": LINE_USER_ID,
        "messages": [{"type": "text", "text": message}],
    }
    resp = requests.post(
        "https://api.line.me/v2/bot/message/push",
        headers=headers, json=payload, timeout=10,
    )
    print(f"[LINE] status={resp.status_code}")


# ── Entry Point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    signals = run_scan()

    print("\n── Top Signals ─────────────────────────────────────")
    print(signals.to_string(index=False) if not signals.empty else "No signals.")

    msg = format_message(signals)
    notify_discord(msg)
    notify_line(msg.replace("**", ""))  # LINE doesn't support markdown
