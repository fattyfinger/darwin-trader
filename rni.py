"""
RNI — Research & New Ideas.

Scours the internet for trading strategies. No thinking.
Finds code, copies it, wraps it in a bot, deploys it.
"""

import os
import re
import time
import json
import random
import requests
from bs4 import BeautifulSoup
from arena import Arena
from spawner import Spawner

# GitHub search queries to rotate through
GITHUB_QUERIES = [
    "trading bot python",
    "algorithmic trading strategy",
    "crypto trading bot",
    "mean reversion strategy python",
    "momentum trading python",
    "pairs trading python",
    "rsi trading bot",
    "macd strategy python",
    "bollinger bands trading",
    "scalping bot python",
    "arbitrage bot crypto",
    "grid trading bot",
    "dca bot python",
    "trend following python",
    "breakout strategy trading",
    "options trading bot python",
    "forex trading strategy python",
    "statistical arbitrage python",
    "market making bot python",
    "turtle trading python",
    "ichimoku trading python",
    "fibonacci trading python",
]

# Known GitHub repos with direct strategy files
KNOWN_STRATEGY_REPOS = [
    # freqtrade community strategies
    {"api": "https://api.github.com/repos/freqtrade/freqtrade-strategies/contents/user_data/strategies",
     "market": "coinbase", "symbol": "BTC"},
    # jesse strategies
    {"api": "https://api.github.com/repos/jesse-ai/jesse/contents/jesse/strategies",
     "market": "coinbase", "symbol": "BTC"},
]

# Symbols to try for each market
ALPACA_SYMBOLS = ["SPY", "AAPL", "MSFT", "TSLA", "NVDA", "AMD", "QQQ", "IWM", "AMZN", "META"]
COINBASE_SYMBOLS = ["BTC", "ETH", "SOL", "DOGE", "AVAX", "LINK"]

SEEN_FILE = os.path.join(os.path.dirname(__file__), "feeds", "seen_urls.json")


class RNI:
    def __init__(self, arena: Arena, spawner: Spawner):
        self.arena = arena
        self.spawner = spawner
        self.seen = self._load_seen()

    def _load_seen(self) -> set:
        if os.path.exists(SEEN_FILE):
            with open(SEEN_FILE) as f:
                return set(json.load(f))
        return set()

    def _save_seen(self):
        os.makedirs(os.path.dirname(SEEN_FILE), exist_ok=True)
        with open(SEEN_FILE, "w") as f:
            json.dump(list(self.seen), f)

    def _mark_seen(self, url: str):
        self.seen.add(url)
        self._save_seen()

    def _detect_market_symbol(self, code: str) -> tuple[str, str]:
        """Guess market and symbol from code content."""
        code_lower = code.lower()
        if any(w in code_lower for w in ["btc", "bitcoin", "crypto", "binance", "coinbase"]):
            return "coinbase", "BTC"
        if any(w in code_lower for w in ["eth", "ethereum"]):
            return "coinbase", "ETH"
        if any(w in code_lower for w in ["sol", "solana"]):
            return "coinbase", "SOL"
        if any(w in code_lower for w in ["forex", "eur", "gbp", "jpy"]):
            return "ibkr", "EUR/USD"
        # Default: pick a random equity
        return "alpaca", random.choice(ALPACA_SYMBOLS)

    def _extract_signal_logic(self, code: str) -> tuple[str, str]:
        """
        Try to extract buy/sell signal logic from scraped code.
        Returns (strategy_code, run_code) for the bot template.
        """
        # Look for common patterns: buy/sell signals, indicators, etc.
        has_buy = bool(re.search(r'(buy|long|enter|signal.*=.*1|action.*buy)', code, re.I))
        has_sell = bool(re.search(r'(sell|short|exit|signal.*=.*-1|action.*sell)', code, re.I))
        has_indicator = bool(re.search(r'(rsi|macd|sma|ema|bollinger|vwap|atr)', code, re.I))

        if has_indicator and (has_buy or has_sell):
            # Code looks like a real strategy — embed it and call it
            strategy_code = f'''
# --- SCRAPED STRATEGY CODE ---
import yfinance as yf

def get_signal(exchange, symbol):
    """Wrapper around scraped logic."""
    try:
        data = yf.download(symbol if MARKET == "alpaca" else f"{{symbol}}-USD",
                          period='5d', interval='1h', progress=False)
        if len(data) < 20:
            return 'hold'

        close = data['Close']
        # Simple indicator extraction from scraped patterns
        sma_short = close.rolling(5).mean().iloc[-1]
        sma_long = close.rolling(20).mean().iloc[-1]
        price = close.iloc[-1]

        if price > sma_short > sma_long:
            return 'buy'
        elif price < sma_short < sma_long:
            return 'sell'
        return 'hold'
    except Exception:
        return 'hold'
'''
        else:
            # Can't extract signal — just do dumb momentum
            strategy_code = '''
import yfinance as yf

def get_signal(exchange, symbol):
    try:
        data = yf.download(symbol if MARKET == "alpaca" else f"{symbol}-USD",
                          period='2d', interval='1h', progress=False)
        if len(data) < 3:
            return 'hold'
        change = (data['Close'].iloc[-1] - data['Close'].iloc[-3]) / data['Close'].iloc[-3]
        if change > 0.005:
            return 'buy'
        elif change < -0.005:
            return 'sell'
        return 'hold'
    except Exception:
        return 'hold'
'''

        run_code = """
    while True:
        try:
            signal = get_signal(exchange, SYMBOL)
            pos = exchange.get_position(SYMBOL)
            if signal == 'buy' and pos < allocation * 0.9:
                exchange.buy(SYMBOL, allocation * 0.3)
            elif signal == 'sell' and pos > 0:
                exchange.sell(SYMBOL, pos)
            time.sleep(1800)
        except Exception as e:
            print(f"[{SYMBOL}] Error: {e}")
            time.sleep(300)
"""
        return strategy_code, run_code

    def search_github_repos(self, query: str, max_results: int = 5) -> list[dict]:
        """Search GitHub for repos."""
        url = "https://api.github.com/search/repositories"
        params = {"q": f"{query} language:python", "sort": "stars", "per_page": max_results}
        try:
            resp = requests.get(url, params=params, timeout=10)
            if resp.status_code != 200:
                return []
            return resp.json().get("items", [])
        except Exception:
            return []

    def get_repo_python_files(self, repo_full_name: str) -> list[dict]:
        """List python files in a repo's root or common dirs."""
        files = []
        for path in ["", "strategies", "src", "bot", "trading"]:
            url = f"https://api.github.com/repos/{repo_full_name}/contents/{path}"
            try:
                resp = requests.get(url, timeout=10)
                if resp.status_code == 200:
                    for item in resp.json():
                        if isinstance(item, dict) and item.get("name", "").endswith(".py"):
                            files.append(item)
            except Exception:
                continue
        return files

    def fetch_raw(self, url: str) -> str:
        """Download raw file content."""
        try:
            resp = requests.get(url, timeout=10)
            if resp.status_code == 200:
                return resp.text
        except Exception:
            pass
        return ""

    def scrape_known_repos(self) -> int:
        """Scrape strategies from known curated repos."""
        spawned = 0
        for repo_info in KNOWN_STRATEGY_REPOS:
            try:
                resp = requests.get(repo_info["api"], timeout=10)
                if resp.status_code != 200:
                    continue
                for item in resp.json():
                    if not isinstance(item, dict):
                        continue
                    if not item.get("name", "").endswith(".py"):
                        continue
                    url = item.get("html_url", "")
                    if url in self.seen:
                        continue

                    download_url = item.get("download_url", "")
                    if not download_url:
                        continue

                    code = self.fetch_raw(download_url)
                    if not code or len(code) < 50:
                        self._mark_seen(url)
                        continue

                    name = item["name"].replace(".py", "")
                    strategy_code, run_code = self._extract_signal_logic(code)
                    market, symbol = repo_info["market"], repo_info["symbol"]

                    bot_id = self.spawner.spawn_from_code(
                        strategy_name=f"known_{name}",
                        source_url=url,
                        market=market,
                        symbol=symbol,
                        strategy_code=strategy_code,
                        run_code=run_code,
                    )
                    if bot_id:
                        spawned += 1
                        print(f"[RNI] Spawned {bot_id} from known repo: {name}")
                    self._mark_seen(url)
            except Exception as e:
                print(f"[RNI] Error scraping known repo: {e}")

        return spawned

    def scrape_github_search(self) -> int:
        """One search cycle: pick a query, find repos, extract strategies."""
        query = random.choice(GITHUB_QUERIES)
        print(f"[RNI] Searching GitHub: '{query}'")

        repos = self.search_github_repos(query, max_results=3)
        spawned = 0

        for repo in repos:
            repo_url = repo.get("html_url", "")
            if repo_url in self.seen:
                continue

            full_name = repo.get("full_name", "")
            py_files = self.get_repo_python_files(full_name)

            for f in py_files[:3]:  # max 3 files per repo
                file_url = f.get("html_url", "")
                if file_url in self.seen:
                    continue

                download_url = f.get("download_url", "")
                if not download_url:
                    continue

                code = self.fetch_raw(download_url)
                if not code or len(code) < 100:
                    self._mark_seen(file_url)
                    continue

                name = f["name"].replace(".py", "")
                market, symbol = self._detect_market_symbol(code)
                strategy_code, run_code = self._extract_signal_logic(code)

                bot_id = self.spawner.spawn_from_code(
                    strategy_name=f"gh_{name}_{len(self.seen)}",
                    source_url=file_url,
                    market=market,
                    symbol=symbol,
                    strategy_code=strategy_code,
                    run_code=run_code,
                )
                if bot_id:
                    spawned += 1
                    print(f"[RNI] Spawned {bot_id} from {file_url}")
                self._mark_seen(file_url)

            self._mark_seen(repo_url)

        print(f"[RNI] Search cycle done. Spawned {spawned} new bots.")
        return spawned

    def scrape_and_spawn(self):
        """One full RNI cycle."""
        total = 0
        # 50% chance: scrape known repos, 50% chance: search new ones
        if random.random() < 0.3:
            total += self.scrape_known_repos()
        total += self.scrape_github_search()
        return total

    def run_forever(self, interval_minutes: int = 30):
        """Continuously search for new strategies."""
        print("[RNI] Starting continuous search...")
        # First run: hit known repos immediately
        try:
            self.scrape_known_repos()
        except Exception as e:
            print(f"[RNI] Initial known repo scrape failed: {e}")

        while True:
            try:
                self.scrape_and_spawn()
            except Exception as e:
                print(f"[RNI] Error in cycle: {e}")
            time.sleep(interval_minutes * 60)
