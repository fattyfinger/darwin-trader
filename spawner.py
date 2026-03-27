"""
Spawner — the brainless bot factory.

Scrapes GitHub, Twitter, and other feeds for trading strategies.
Converts them into executable bots. No evaluation, no backtesting,
no opinions. Just copy-paste and deploy. Let nature sort it out.
"""

import os
import re
import json
import uuid
import time
import requests
from bs4 import BeautifulSoup
from arena import Arena, BotRecord
from bouncer import is_twin
from config import TOTAL_BANKROLL, MAX_BOTS, MIN_BOT_ALLOCATION
from backtester import backtest_strategy, save_result, print_result

BOTS_DIR = os.path.join(os.path.dirname(__file__), "bots")
FEEDS_DIR = os.path.join(os.path.dirname(__file__), "feeds")

# Template for generated bots
BOT_TEMPLATE = '''"""
Auto-generated trading bot.
Strategy: {strategy_name}
Source: {source_url}
Market: {market}
Generated: {timestamp}
"""

import time

SYMBOL = "{symbol}"
MARKET = "{market}"

{strategy_code}

def run(exchange, allocation):
    """Main loop. Exchange is an Exchange object, allocation is $ available."""
    print(f"[{{SYMBOL}}] Starting with ${{allocation:.2f}}")
    {run_code}
'''


class Spawner:
    def __init__(self, arena: Arena):
        self.arena = arena
        os.makedirs(BOTS_DIR, exist_ok=True)
        os.makedirs(FEEDS_DIR, exist_ok=True)

    @staticmethod
    def _extract_signal_fn(strategy_code: str):
        """
        Extract a signal function from strategy code for backtesting.

        Monkey-patches yfinance.download so that when the strategy calls it,
        it gets the backtester's historical data slice instead of live data.
        """
        import yfinance as yf
        import threading

        # Thread-local storage for the data the backtester wants to inject
        _backtest_data = threading.local()

        original_download = yf.download

        def patched_download(*args, **kwargs):
            if hasattr(_backtest_data, 'current_data') and _backtest_data.current_data is not None:
                return _backtest_data.current_data
            return original_download(*args, **kwargs)

        namespace = {'yf': yf}
        # Patch yf.download in the strategy's namespace
        yf.download = patched_download

        try:
            exec(strategy_code, namespace)
        finally:
            yf.download = original_download

        if 'get_signal' not in namespace:
            for name, obj in namespace.items():
                if callable(obj) and name not in ('__builtins__', 'yf'):
                    namespace['get_signal'] = obj
                    break

        if 'get_signal' not in namespace:
            raise ValueError("No signal function found in strategy code")

        raw_fn = namespace['get_signal']

        def signal_fn(data, exchange, symbol):
            _backtest_data.current_data = data
            try:
                try:
                    return raw_fn(exchange, symbol)
                except TypeError:
                    return raw_fn(data)
            finally:
                _backtest_data.current_data = None

        return signal_fn

    def _allocate_new_bot(self) -> float:
        """Figure out how much $ to give a new bot."""
        living = self.arena.get_living()
        if len(living) >= MAX_BOTS:
            return 0  # arena is full, wait for reaper
        remaining = TOTAL_BANKROLL - sum(b.allocation for b in living)
        alloc = max(MIN_BOT_ALLOCATION, remaining / max(1, MAX_BOTS - len(living)))
        return min(alloc, remaining)

    def spawn_from_code(self, strategy_name: str, source_url: str, market: str,
                        symbol: str, strategy_code: str, run_code: str) -> str:
        """Create a bot from raw strategy code. Returns bot_id."""
        alloc = self._allocate_new_bot()
        if alloc <= 0:
            return None

        bot_id = f"bot_{uuid.uuid4().hex[:8]}"

        # Bouncer check — reject twins
        if is_twin(strategy_code, bot_id):
            return None

        # Backtest gate — must be profitable on historical data
        is_crypto = market == "coinbase"
        try:
            signal_fn = self._extract_signal_fn(strategy_code)
            result = backtest_strategy(
                strategy_name=strategy_name,
                signal_fn=signal_fn,
                symbol=symbol,
                capital=20.0,
                period="6mo",
                interval="1h",
                is_crypto=is_crypto,
            )
            print_result(result)
            save_result(result)
            if result.pnl <= 0:
                print(f"[SPAWNER] REJECTED {bot_id}: {strategy_name} failed backtest (P&L: ${result.pnl:+.2f})")
                return None
            print(f"[SPAWNER] PASSED backtest: {strategy_name} P&L: ${result.pnl:+.2f}, Sharpe: {result.sharpe}")
        except Exception as e:
            print(f"[SPAWNER] Backtest error for {strategy_name}: {e} — deploying anyway")

        code = BOT_TEMPLATE.format(
            strategy_name=strategy_name,
            source_url=source_url,
            market=market,
            symbol=symbol,
            timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
            strategy_code=strategy_code,
            run_code=run_code,
        )

        bot_path = os.path.join(BOTS_DIR, f"{bot_id}.py")
        with open(bot_path, "w") as f:
            f.write(code)

        record = BotRecord(
            bot_id=bot_id,
            strategy_name=strategy_name,
            source_url=source_url,
            market=market,
            allocation=alloc,
            module_path=bot_path,
        )
        self.arena.register(record)
        print(f"[SPAWNER] Created {bot_id}: {strategy_name} on {market}/{symbol} with ${alloc:.2f}")
        return bot_id

    def scrape_github(self, query: str = "trading bot python", max_results: int = 5) -> list[dict]:
        """Search GitHub for trading strategy repos."""
        url = "https://api.github.com/search/repositories"
        params = {"q": query, "sort": "stars", "order": "desc", "per_page": max_results}
        resp = requests.get(url, params=params, timeout=10)
        if resp.status_code != 200:
            print(f"[SPAWNER] GitHub search failed: {resp.status_code}")
            return []

        results = []
        for repo in resp.json().get("items", []):
            results.append({
                "name": repo["name"],
                "url": repo["html_url"],
                "description": repo.get("description", ""),
                "stars": repo["stargazers_count"],
            })
        return results

    def scrape_github_file(self, repo_url: str, filepath: str) -> str:
        """Grab a raw file from a GitHub repo."""
        # Convert github.com URL to raw content URL
        raw_url = repo_url.replace("github.com", "raw.githubusercontent.com")
        raw_url = raw_url.replace("/blob/", "/")
        if "/tree/" not in raw_url and not raw_url.endswith("/"):
            raw_url += "/main/"
        raw_url += filepath
        resp = requests.get(raw_url, timeout=10)
        return resp.text if resp.status_code == 200 else ""

    def spawn_simple_strategies(self):
        """
        Spawn a set of dead-simple hardcoded strategies.
        These are the 'primordial soup' — dumb strategies that
        exist just to populate the arena on day one.
        """
        strategies = [
            {
                "name": "momentum_1h",
                "market": "alpaca",
                "symbol": "SPY",
                "code": """
def get_signal(exchange, symbol):
    import yfinance as yf
    data = yf.download(symbol, period='1d', interval='1h', progress=False)
    if len(data) < 2:
        return 'hold'
    last_two = data['Close'].iloc[-2:]
    change = (last_two.iloc[-1] - last_two.iloc[0]) / last_two.iloc[0]
    if change > 0.001:
        return 'buy'
    elif change < -0.001:
        return 'sell'
    return 'hold'
""",
                "run": """
    while True:
        try:
            signal = get_signal(exchange, SYMBOL)
            pos = exchange.get_position(SYMBOL)
            if signal == 'buy' and pos < allocation * 0.9:
                exchange.buy(SYMBOL, allocation * 0.5)
            elif signal == 'sell' and pos > 0:
                exchange.sell(SYMBOL, pos)
            time.sleep(3600)
        except Exception as e:
            print(f"[{SYMBOL}] Error: {e}")
            time.sleep(60)
""",
            },
            {
                "name": "mean_revert_btc",
                "market": "coinbase",
                "symbol": "BTC",
                "code": """
def get_signal(exchange, symbol):
    import yfinance as yf
    data = yf.download(f'{symbol}-USD', period='5d', interval='1h', progress=False)
    if len(data) < 20:
        return 'hold'
    sma = data['Close'].rolling(20).mean().iloc[-1]
    price = data['Close'].iloc[-1]
    if price < sma * 0.98:
        return 'buy'
    elif price > sma * 1.02:
        return 'sell'
    return 'hold'
""",
                "run": """
    while True:
        try:
            signal = get_signal(exchange, SYMBOL)
            pos = exchange.get_position(SYMBOL)
            if signal == 'buy' and pos < allocation * 0.9:
                exchange.buy(SYMBOL, allocation * 0.3)
            elif signal == 'sell' and pos > 0:
                exchange.sell(SYMBOL, pos)
            time.sleep(3600)
        except Exception as e:
            print(f"[{SYMBOL}] Error: {e}")
            time.sleep(60)
""",
            },
            {
                "name": "rsi_oversold_eth",
                "market": "coinbase",
                "symbol": "ETH",
                "code": """
def compute_rsi(prices, period=14):
    deltas = [prices[i] - prices[i-1] for i in range(1, len(prices))]
    gains = [d if d > 0 else 0 for d in deltas]
    losses = [-d if d < 0 else 0 for d in deltas]
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))

def get_signal(exchange, symbol):
    import yfinance as yf
    data = yf.download(f'{symbol}-USD', period='5d', interval='1h', progress=False)
    if len(data) < 20:
        return 'hold'
    prices = data['Close'].tolist()
    rsi = compute_rsi(prices)
    if rsi < 30:
        return 'buy'
    elif rsi > 70:
        return 'sell'
    return 'hold'
""",
                "run": """
    while True:
        try:
            signal = get_signal(exchange, SYMBOL)
            pos = exchange.get_position(SYMBOL)
            if signal == 'buy' and pos < allocation * 0.9:
                exchange.buy(SYMBOL, allocation * 0.4)
            elif signal == 'sell' and pos > 0:
                exchange.sell(SYMBOL, pos)
            time.sleep(1800)
        except Exception as e:
            print(f"[{SYMBOL}] Error: {e}")
            time.sleep(60)
""",
            },
            {
                "name": "breakout_aapl",
                "market": "alpaca",
                "symbol": "AAPL",
                "code": """
def get_signal(exchange, symbol):
    import yfinance as yf
    data = yf.download(symbol, period='5d', interval='1h', progress=False)
    if len(data) < 20:
        return 'hold'
    high_20 = data['High'].rolling(20).max().iloc[-1]
    low_20 = data['Low'].rolling(20).min().iloc[-1]
    price = data['Close'].iloc[-1]
    if price >= high_20:
        return 'buy'
    elif price <= low_20:
        return 'sell'
    return 'hold'
""",
                "run": """
    while True:
        try:
            signal = get_signal(exchange, SYMBOL)
            pos = exchange.get_position(SYMBOL)
            if signal == 'buy' and pos < allocation * 0.9:
                exchange.buy(SYMBOL, allocation * 0.5)
            elif signal == 'sell' and pos > 0:
                exchange.sell(SYMBOL, pos)
            time.sleep(3600)
        except Exception as e:
            print(f"[{SYMBOL}] Error: {e}")
            time.sleep(60)
""",
            },
            {
                "name": "vwap_cross_msft",
                "market": "alpaca",
                "symbol": "MSFT",
                "code": """
def get_signal(exchange, symbol):
    import yfinance as yf
    data = yf.download(symbol, period='1d', interval='5m', progress=False)
    if len(data) < 10:
        return 'hold'
    typical = (data['High'] + data['Low'] + data['Close']) / 3
    vwap = (typical * data['Volume']).cumsum() / data['Volume'].cumsum()
    price = data['Close'].iloc[-1]
    if price > vwap.iloc[-1] * 1.001:
        return 'buy'
    elif price < vwap.iloc[-1] * 0.999:
        return 'sell'
    return 'hold'
""",
                "run": """
    while True:
        try:
            signal = get_signal(exchange, SYMBOL)
            pos = exchange.get_position(SYMBOL)
            if signal == 'buy' and pos < allocation * 0.9:
                exchange.buy(SYMBOL, allocation * 0.5)
            elif signal == 'sell' and pos > 0:
                exchange.sell(SYMBOL, pos)
            time.sleep(900)
        except Exception as e:
            print(f"[{SYMBOL}] Error: {e}")
            time.sleep(60)
""",
            },
        ]

        for s in strategies:
            self.spawn_from_code(
                strategy_name=s["name"],
                source_url="hardcoded/primordial",
                market=s["market"],
                symbol=s["symbol"],
                strategy_code=s["code"],
                run_code=s["run"],
            )
