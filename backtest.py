"""
backtest.py — Vectorized Backtesting Engine
Tests RSI(2) Mean Reversion strategy on historical data.
Usage: python backtest.py [--ticker SPY] [--years 10]
"""

import argparse
import yfinance as yf
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
from datetime import datetime, timedelta

# ── Strategy Parameters (must match scanner.py) ───────────────────────────────
RSI2_ENTRY  = 10
RSI2_EXIT   = 65
SMA200_FILTER = True
HOLD_DAYS   = 3
STOP_PCT    = 0.03   # 3% stop loss
TARGET_PCT  = 0.03   # 3% target (1:1 RR, compensated by win rate)


def rsi(series: pd.Series, period: int) -> pd.Series:
    delta = series.diff()
    gain  = delta.clip(lower=0).ewm(com=period - 1, adjust=False).mean()
    loss  = (-delta.clip(upper=0)).ewm(com=period - 1, adjust=False).mean()
    return 100 - (100 / (1 + gain / loss.replace(0, np.nan)))


def run_backtest(ticker: str, years: int = 10) -> dict:
    print(f"\nBacktesting {ticker} over {years} years...")
    end   = datetime.today()
    start = end - timedelta(days=years * 365 + 210)

    df = yf.download(ticker, start=start, end=end, auto_adjust=True, progress=False)
    df = df.dropna()
    if len(df) < 250:
        raise ValueError(f"Insufficient data for {ticker}")

    # ── Compute indicators ───────────────────────────────────────
    df["rsi2"]   = rsi(df["Close"], 2)
    df["rsi14"]  = rsi(df["Close"], 14)
    df["sma200"] = df["Close"].rolling(200).mean()
    df["sma20"]  = df["Close"].rolling(20).mean()
    df = df.dropna()

    # Trim to requested years after warmup
    df = df.iloc[-(years * 252):]

    # ── Signal generation (end-of-day) ───────────────────────────
    df["signal"] = (
        (df["rsi2"] < RSI2_ENTRY) &
        (~SMA200_FILTER | (df["Close"] > df["sma200"]))
    ).astype(int)

    # ── Trade simulation ─────────────────────────────────────────
    trades = []
    in_trade   = False
    entry_price = 0.0
    entry_date  = None
    hold_count  = 0

    closes = df["Close"].values
    rsi2v  = df["rsi2"].values
    dates  = df.index.tolist()

    for i in range(1, len(df)):
        if in_trade:
            ret    = (closes[i] - entry_price) / entry_price
            hold_count += 1
            exit_reason = None

            if ret <= -STOP_PCT:
                exit_reason = "stop"
            elif ret >= TARGET_PCT:
                exit_reason = "target"
            elif rsi2v[i] >= RSI2_EXIT:
                exit_reason = "rsi_exit"
            elif hold_count >= HOLD_DAYS:
                exit_reason = "timeout"

            if exit_reason:
                trades.append({
                    "entry_date":  entry_date,
                    "exit_date":   dates[i],
                    "entry_price": round(entry_price, 4),
                    "exit_price":  round(closes[i], 4),
                    "return_pct":  round(ret * 100, 3),
                    "hold_days":   hold_count,
                    "exit_reason": exit_reason,
                    "win":         ret > 0,
                })
                in_trade = False

        elif df["signal"].iloc[i - 1] == 1 and not in_trade:
            # Enter at next open (approximate with close + small slippage)
            entry_price = closes[i] * 1.001   # 0.1% slippage
            entry_date  = dates[i]
            hold_count  = 0
            in_trade    = True

    if not trades:
        print("No trades generated.")
        return {}

    trades_df = pd.DataFrame(trades)

    # ── Metrics ───────────────────────────────────────────────────
    n           = len(trades_df)
    wins        = trades_df["win"].sum()
    win_rate    = wins / n
    avg_ret     = trades_df["return_pct"].mean()
    avg_win     = trades_df[trades_df["win"]]["return_pct"].mean()
    avg_loss    = trades_df[~trades_df["win"]]["return_pct"].mean()
    rr_ratio    = abs(avg_win / avg_loss) if avg_loss != 0 else np.nan
    expectancy  = (win_rate * avg_win) + ((1 - win_rate) * avg_loss)
    total_ret   = trades_df["return_pct"].sum()
    sharpe      = (avg_ret / trades_df["return_pct"].std()) * np.sqrt(252 / trades_df["hold_days"].mean())

    # Max drawdown on equity curve
    equity = (trades_df["return_pct"] / 100 + 1).cumprod()
    roll_max   = equity.cummax()
    drawdown   = (equity - roll_max) / roll_max
    max_dd     = drawdown.min() * 100

    metrics = {
        "ticker":       ticker,
        "years":        years,
        "n_trades":     n,
        "win_rate":     round(win_rate * 100, 1),
        "avg_return":   round(avg_ret, 3),
        "avg_win":      round(avg_win, 3),
        "avg_loss":     round(avg_loss, 3),
        "rr_ratio":     round(rr_ratio, 2),
        "expectancy":   round(expectancy, 3),
        "total_return": round(total_ret, 1),
        "sharpe":       round(sharpe, 2),
        "max_drawdown": round(max_dd, 1),
        "avg_hold":     round(trades_df["hold_days"].mean(), 1),
    }

    # ── Print results ─────────────────────────────────────────────
    print("\n" + "═" * 52)
    print(f"  Backtest Results: {ticker} ({years}Y)")
    print("═" * 52)
    print(f"  Trades:        {n:>8}")
    print(f"  Win Rate:      {metrics['win_rate']:>7}%")
    print(f"  Avg Return:    {metrics['avg_return']:>7}%  per trade")
    print(f"  Avg Win:       {metrics['avg_win']:>7}%")
    print(f"  Avg Loss:      {metrics['avg_loss']:>7}%")
    print(f"  R/R Ratio:     {metrics['rr_ratio']:>8}")
    print(f"  Expectancy:    {metrics['expectancy']:>7}%  per trade")
    print(f"  Total Return:  {metrics['total_return']:>7}%  (sum of trades)")
    print(f"  Sharpe:        {metrics['sharpe']:>8}")
    print(f"  Max Drawdown:  {metrics['max_drawdown']:>7}%")
    print(f"  Avg Hold:      {metrics['avg_hold']:>5} days")
    print("═" * 52)

    # ── Plot ───────────────────────────────────────────────────────
    plot_backtest(trades_df, equity, metrics, ticker)

    return metrics


def plot_backtest(trades_df, equity, metrics, ticker):
    fig = plt.figure(figsize=(14, 9), facecolor="#0d1117")
    gs  = gridspec.GridSpec(2, 2, figure=fig, hspace=0.4, wspace=0.35)

    color_main = "#58a6ff"
    color_win  = "#3fb950"
    color_loss = "#f85149"
    text_color = "#c9d1d9"
    plt.rcParams.update({"text.color": text_color, "axes.labelcolor": text_color,
                         "xtick.color": text_color, "ytick.color": text_color})

    # 1. Equity Curve
    ax1 = fig.add_subplot(gs[0, :])
    ax1.set_facecolor("#161b22")
    ax1.plot(equity.values, color=color_main, linewidth=1.5)
    ax1.fill_between(range(len(equity)), 1, equity.values,
                     where=equity.values >= 1, alpha=0.15, color=color_win)
    ax1.fill_between(range(len(equity)), 1, equity.values,
                     where=equity.values < 1, alpha=0.15, color=color_loss)
    ax1.axhline(1, color="#444c56", linewidth=0.8, linestyle="--")
    ax1.set_title(f"{ticker} — Equity Curve ({metrics['n_trades']} trades, "
                  f"{metrics['win_rate']}% WR, Expectancy {metrics['expectancy']}%/trade)",
                  color=text_color, fontsize=11, pad=10)
    ax1.set_xlabel("Trade #")
    ax1.set_ylabel("Portfolio Multiplier")
    ax1.spines[:].set_color("#30363d")

    # 2. Return Distribution
    ax2 = fig.add_subplot(gs[1, 0])
    ax2.set_facecolor("#161b22")
    wins_data  = trades_df[trades_df["win"]]["return_pct"]
    losses_data = trades_df[~trades_df["win"]]["return_pct"]
    ax2.hist(wins_data,   bins=25, color=color_win,  alpha=0.7, label="Win")
    ax2.hist(losses_data, bins=25, color=color_loss, alpha=0.7, label="Loss")
    ax2.axvline(0, color=text_color, linewidth=0.8)
    ax2.axvline(metrics["avg_return"], color=color_main, linewidth=1.5,
                linestyle="--", label=f"Mean {metrics['avg_return']}%")
    ax2.set_title("Return Distribution", color=text_color)
    ax2.set_xlabel("Return %")
    ax2.legend(facecolor="#161b22", labelcolor=text_color)
    ax2.spines[:].set_color("#30363d")

    # 3. Exit Reason Breakdown
    ax3 = fig.add_subplot(gs[1, 1])
    ax3.set_facecolor("#161b22")
    exit_counts = trades_df["exit_reason"].value_counts()
    colors_pie  = [color_win, color_loss, color_main, "#d29922"]
    wedges, texts, autotexts = ax3.pie(
        exit_counts.values, labels=exit_counts.index,
        autopct="%1.0f%%", colors=colors_pie[:len(exit_counts)],
        textprops={"color": text_color}
    )
    for at in autotexts:
        at.set_color("#0d1117")
        at.set_fontweight("bold")
    ax3.set_title("Exit Reason", color=text_color)

    plt.suptitle(
        f"RSI(2) Mean Reversion Backtest | {ticker} | "
        f"Sharpe {metrics['sharpe']} | Max DD {metrics['max_drawdown']}%",
        color=text_color, fontsize=12, y=1.01
    )

    out = f"backtest_{ticker}.png"
    plt.savefig(out, dpi=150, bbox_inches="tight", facecolor="#0d1117")
    print(f"\n  Chart saved → {out}")
    plt.show()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RSI(2) Backtest")
    parser.add_argument("--ticker", default="SPY",  help="Ticker symbol")
    parser.add_argument("--years",  default=10, type=int, help="Years of history")
    args = parser.parse_args()

    run_backtest(args.ticker, args.years)
