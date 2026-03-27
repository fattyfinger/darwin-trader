"""
Backtester — replay historical data through bot strategies.

No opinions. Just: did this strategy make or lose money over the last N days?
Outputs a report per strategy with P&L, win rate, max drawdown, trade count.
"""

import sys
import os
import time
import json
from dataclasses import dataclass, field

sys.path.insert(0, os.path.dirname(__file__))

import yfinance as yf
import pandas as pd

RESULTS_DIR = os.path.join(os.path.dirname(__file__), "backtest_results")


@dataclass
class Trade:
    timestamp: str
    side: str  # "buy" or "sell"
    symbol: str
    price: float
    amount_usd: float
    position_after: float


@dataclass
class BacktestResult:
    strategy_name: str
    symbol: str
    period: str
    starting_capital: float
    ending_capital: float
    pnl: float
    pnl_pct: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    max_drawdown: float
    max_drawdown_pct: float
    sharpe: float
    trades: list


class FakeExchange:
    """Simulated exchange that replays historical prices."""

    def __init__(self, price_series: pd.Series, starting_capital: float):
        self.prices = price_series
        self.current_idx = 0
        self.cash = starting_capital
        self.position_qty = 0.0
        self.trades: list[Trade] = []
        self.equity_curve: list[float] = [starting_capital]

    def set_time(self, idx: int):
        self.current_idx = idx

    def get_price(self, symbol: str) -> float:
        return float(self.prices.iloc[self.current_idx])

    def get_position(self, symbol: str) -> float:
        return self.position_qty * self.get_price(symbol)

    def get_balance(self) -> float:
        return self.cash

    def buy(self, symbol: str, amount_usd: float) -> dict:
        price = self.get_price(symbol)
        actual_amount = min(amount_usd, self.cash)
        if actual_amount <= 0:
            return {"status": "skipped", "reason": "no cash"}
        qty = actual_amount / price
        self.position_qty += qty
        self.cash -= actual_amount
        self.trades.append(Trade(
            timestamp=str(self.prices.index[self.current_idx]),
            side="buy", symbol=symbol, price=price,
            amount_usd=actual_amount,
            position_after=self.position_qty,
        ))
        return {"status": "filled", "qty": qty, "price": price}

    def sell(self, symbol: str, amount_usd: float) -> dict:
        price = self.get_price(symbol)
        position_value = self.position_qty * price
        actual_amount = min(amount_usd, position_value)
        if actual_amount <= 0:
            return {"status": "skipped", "reason": "no position"}
        qty = actual_amount / price
        self.position_qty -= qty
        self.cash += actual_amount
        self.trades.append(Trade(
            timestamp=str(self.prices.index[self.current_idx]),
            side="sell", symbol=symbol, price=price,
            amount_usd=actual_amount,
            position_after=self.position_qty,
        ))
        return {"status": "filled", "qty": qty, "price": price}

    def snapshot_equity(self):
        price = float(self.prices.iloc[self.current_idx])
        equity = self.cash + self.position_qty * price
        self.equity_curve.append(equity)
        return equity


def compute_max_drawdown(equity_curve: list[float]) -> tuple[float, float]:
    """Returns (max_drawdown_usd, max_drawdown_pct)."""
    peak = equity_curve[0]
    max_dd = 0.0
    max_dd_pct = 0.0
    for eq in equity_curve:
        if eq > peak:
            peak = eq
        dd = peak - eq
        dd_pct = dd / peak if peak > 0 else 0
        if dd > max_dd:
            max_dd = dd
            max_dd_pct = dd_pct
    return max_dd, max_dd_pct


def compute_sharpe(equity_curve: list[float]) -> float:
    """Annualized Sharpe ratio from equity curve."""
    if len(equity_curve) < 3:
        return 0.0
    returns = [(equity_curve[i] - equity_curve[i-1]) / equity_curve[i-1]
               for i in range(1, len(equity_curve)) if equity_curve[i-1] > 0]
    if not returns:
        return 0.0
    avg = sum(returns) / len(returns)
    var = sum((r - avg) ** 2 for r in returns) / len(returns)
    std = var ** 0.5
    if std == 0:
        return 0.0
    # Assume hourly data, ~252*6.5 trading hours/year
    return (avg / std) * (252 * 6.5) ** 0.5


def download_data(symbol: str, period: str = "6mo", interval: str = "1h",
                  is_crypto: bool = False) -> pd.DataFrame:
    """Download historical data via yfinance."""
    ticker = f"{symbol}-USD" if is_crypto else symbol
    print(f"[BACKTEST] Downloading {ticker} ({period}, {interval})...")
    data = yf.download(ticker, period=period, interval=interval, progress=False)
    if data.empty:
        raise ValueError(f"No data for {ticker}")
    # Flatten multi-level columns so data['Close'] returns a Series
    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)
    print(f"[BACKTEST] Got {len(data)} bars for {ticker}")
    return data


def download_data_raw(symbol: str, period: str = "6mo", interval: str = "1h",
                      is_crypto: bool = False) -> pd.DataFrame:
    """Download data keeping original yfinance MultiIndex format (for strategy compatibility)."""
    ticker = f"{symbol}-USD" if is_crypto else symbol
    print(f"[BACKTEST] Downloading {ticker} ({period}, {interval})...")
    data = yf.download(ticker, period=period, interval=interval, progress=False)
    if data.empty:
        raise ValueError(f"No data for {ticker}")
    print(f"[BACKTEST] Got {len(data)} bars for {ticker}")
    return data


def backtest_strategy(strategy_name: str, signal_fn, symbol: str,
                      capital: float = 100.0, period: str = "6mo",
                      interval: str = "1h", is_crypto: bool = False) -> BacktestResult:
    """
    Run a strategy against historical data.

    signal_fn(data_so_far: pd.DataFrame, exchange: FakeExchange, symbol: str) -> str
        Must return 'buy', 'sell', or 'hold'
    """
    # Flat data for backtester internals (price series)
    data = download_data(symbol, period, interval, is_crypto)
    # Raw data with original yfinance MultiIndex columns for strategy compatibility
    data_raw = download_data_raw(symbol, period, interval, is_crypto)
    close = data['Close']

    exchange = FakeExchange(close, capital)
    warmup = min(30, len(data) // 4)  # warmup period for indicators

    print(f"[BACKTEST] Running {strategy_name} on {symbol} ({len(data)} bars, {warmup} warmup)...")

    for i in range(warmup, len(data)):
        exchange.set_time(i)
        # Pass raw (MultiIndex) data to signal function — matches what yf.download returns
        data_so_far = data_raw.iloc[:i+1]

        try:
            signal = signal_fn(data_so_far, exchange, symbol)
        except Exception:
            signal = 'hold'

        pos_value = exchange.get_position(symbol)
        if signal == 'buy' and pos_value < capital * 0.9:
            exchange.buy(symbol, capital * 0.3)
        elif signal == 'sell' and pos_value > 0:
            exchange.sell(symbol, pos_value)

        exchange.snapshot_equity()

    # Final liquidation
    exchange.set_time(len(data) - 1)
    final_pos = exchange.get_position(symbol)
    if final_pos > 0:
        exchange.sell(symbol, final_pos)
    exchange.snapshot_equity()

    # Compute results
    ending = exchange.cash
    pnl = ending - capital
    max_dd, max_dd_pct = compute_max_drawdown(exchange.equity_curve)
    sharpe = compute_sharpe(exchange.equity_curve)

    # Win/loss counting
    buy_prices = []
    wins = 0
    losses = 0
    for t in exchange.trades:
        if t.side == 'buy':
            buy_prices.append(t.price)
        elif t.side == 'sell' and buy_prices:
            avg_buy = sum(buy_prices) / len(buy_prices)
            if t.price > avg_buy:
                wins += 1
            else:
                losses += 1
            buy_prices = []

    total_trades = len(exchange.trades)
    win_rate = wins / (wins + losses) if (wins + losses) > 0 else 0.0

    result = BacktestResult(
        strategy_name=strategy_name,
        symbol=symbol,
        period=period,
        starting_capital=capital,
        ending_capital=round(ending, 2),
        pnl=round(pnl, 2),
        pnl_pct=round(pnl / capital * 100, 2),
        total_trades=total_trades,
        winning_trades=wins,
        losing_trades=losses,
        win_rate=round(win_rate * 100, 2),
        max_drawdown=round(max_dd, 2),
        max_drawdown_pct=round(max_dd_pct * 100, 2),
        sharpe=round(sharpe, 2),
        trades=[{
            "time": t.timestamp, "side": t.side,
            "price": round(t.price, 4), "amount": round(t.amount_usd, 2)
        } for t in exchange.trades],
    )

    return result


def print_result(r: BacktestResult):
    """Pretty print a backtest result."""
    print(f"\n{'='*60}")
    print(f"  {r.strategy_name} on {r.symbol} ({r.period})")
    print(f"{'='*60}")
    marker = "+" if r.pnl >= 0 else "-"
    print(f"  [{marker}] P&L: ${r.pnl:+.2f} ({r.pnl_pct:+.1f}%)")
    print(f"  Starting: ${r.starting_capital:.2f}  Ending: ${r.ending_capital:.2f}")
    print(f"  Trades: {r.total_trades}  Wins: {r.winning_trades}  Losses: {r.losing_trades}  Win rate: {r.win_rate}%")
    print(f"  Max drawdown: ${r.max_drawdown:.2f} ({r.max_drawdown_pct:.1f}%)")
    print(f"  Sharpe: {r.sharpe}")


def save_result(r: BacktestResult):
    os.makedirs(RESULTS_DIR, exist_ok=True)
    path = os.path.join(RESULTS_DIR, f"{r.strategy_name}_{r.symbol}.json")
    with open(path, "w") as f:
        json.dump({
            "strategy": r.strategy_name,
            "symbol": r.symbol,
            "period": r.period,
            "starting_capital": r.starting_capital,
            "ending_capital": r.ending_capital,
            "pnl": r.pnl,
            "pnl_pct": r.pnl_pct,
            "total_trades": r.total_trades,
            "winning_trades": r.winning_trades,
            "losing_trades": r.losing_trades,
            "win_rate": r.win_rate,
            "max_drawdown": r.max_drawdown,
            "max_drawdown_pct": r.max_drawdown_pct,
            "sharpe": r.sharpe,
            "trades": r.trades,
        }, f, indent=2)
    print(f"[BACKTEST] Saved to {path}")


# ============================================================
# STRATEGY SIGNAL FUNCTIONS
# These match the primordial bots in spawner.py
# ============================================================

def _col(data, col_name):
    """Extract a column as a flat Series, handling both flat and MultiIndex columns."""
    c = data[col_name]
    if isinstance(c, pd.DataFrame):
        return c.iloc[:, 0]
    return c


def signal_momentum(data: pd.DataFrame, exchange, symbol: str) -> str:
    if len(data) < 3:
        return 'hold'
    close = _col(data, 'Close')
    change = (close.iloc[-1] - close.iloc[-2]) / close.iloc[-2]
    if change > 0.001:
        return 'buy'
    elif change < -0.001:
        return 'sell'
    return 'hold'


def signal_mean_reversion(data: pd.DataFrame, exchange, symbol: str) -> str:
    if len(data) < 20:
        return 'hold'
    close = _col(data, 'Close')
    sma = close.rolling(20).mean().iloc[-1]
    price = close.iloc[-1]
    if price < sma * 0.98:
        return 'buy'
    elif price > sma * 1.02:
        return 'sell'
    return 'hold'


def signal_rsi(data: pd.DataFrame, exchange, symbol: str) -> str:
    if len(data) < 20:
        return 'hold'
    close = _col(data, 'Close')
    delta = close.diff()
    gain = delta.where(delta > 0, 0.0).rolling(14).mean().iloc[-1]
    loss = (-delta.where(delta < 0, 0.0)).rolling(14).mean().iloc[-1]
    if loss == 0:
        rsi = 100
    else:
        rsi = 100 - (100 / (1 + gain / loss))
    if rsi < 30:
        return 'buy'
    elif rsi > 70:
        return 'sell'
    return 'hold'


def signal_breakout(data: pd.DataFrame, exchange, symbol: str) -> str:
    if len(data) < 20:
        return 'hold'
    high_20 = _col(data, 'High').rolling(20).max().iloc[-1]
    low_20 = _col(data, 'Low').rolling(20).min().iloc[-1]
    price = _col(data, 'Close').iloc[-1]
    if price >= high_20:
        return 'buy'
    elif price <= low_20:
        return 'sell'
    return 'hold'


def signal_vwap(data: pd.DataFrame, exchange, symbol: str) -> str:
    if len(data) < 10:
        return 'hold'
    typical = (_col(data, 'High') + _col(data, 'Low') + _col(data, 'Close')) / 3
    vwap = (typical * _col(data, 'Volume')).cumsum() / _col(data, 'Volume').cumsum()
    price = _col(data, 'Close').iloc[-1]
    if price > vwap.iloc[-1] * 1.001:
        return 'buy'
    elif price < vwap.iloc[-1] * 0.999:
        return 'sell'
    return 'hold'


# ============================================================
# MAIN — run all primordial strategies through backtest
# ============================================================

STRATEGIES = [
    {"name": "momentum_1h", "signal": signal_momentum, "symbol": "SPY", "crypto": False},
    {"name": "mean_revert_btc", "signal": signal_mean_reversion, "symbol": "BTC", "crypto": True},
    {"name": "rsi_oversold_eth", "signal": signal_rsi, "symbol": "ETH", "crypto": True},
    {"name": "breakout_aapl", "signal": signal_breakout, "symbol": "AAPL", "crypto": False},
    {"name": "vwap_cross_msft", "signal": signal_vwap, "symbol": "MSFT", "crypto": False},
]


def main():
    print("=" * 60)
    print("  DARWIN TRADER — BACKTESTER")
    print("  Testing all primordial strategies against 6 months of data")
    print("=" * 60)

    results = []
    for s in STRATEGIES:
        try:
            r = backtest_strategy(
                strategy_name=s["name"],
                signal_fn=s["signal"],
                symbol=s["symbol"],
                capital=20.0,  # $20 per bot (5 bots, $100 total)
                period="6mo",
                interval="1h",
                is_crypto=s["crypto"],
            )
            print_result(r)
            save_result(r)
            results.append(r)
        except Exception as e:
            print(f"\n[BACKTEST] FAILED: {s['name']} — {e}")

    # Summary
    if results:
        print(f"\n{'='*60}")
        print(f"  SUMMARY")
        print(f"{'='*60}")
        total_pnl = sum(r.pnl for r in results)
        print(f"  Total P&L across all strategies: ${total_pnl:+.2f}")
        print()
        for r in sorted(results, key=lambda x: x.pnl, reverse=True):
            marker = "+" if r.pnl >= 0 else "-"
            print(f"  [{marker}] {r.strategy_name:25s} ${r.pnl:>+8.2f} ({r.pnl_pct:>+6.1f}%)  "
                  f"Win: {r.win_rate:5.1f}%  DD: {r.max_drawdown_pct:5.1f}%  Sharpe: {r.sharpe:>6.2f}")

        winners = [r for r in results if r.pnl > 0]
        losers = [r for r in results if r.pnl <= 0]
        print(f"\n  Winners: {len(winners)}  Losers: {len(losers)}")
        if total_pnl > 0:
            print(f"  VERDICT: System would have made ${total_pnl:.2f} over 6 months")
        else:
            print(f"  VERDICT: System would have lost ${abs(total_pnl):.2f} over 6 months")


if __name__ == "__main__":
    main()
