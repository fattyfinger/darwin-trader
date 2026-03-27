"""Configuration — add your API keys here or use .env file."""

import os
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

# Alpaca (paper trading for tonight)
ALPACA_API_KEY = os.environ.get("ALPACA_API_KEY", "")
ALPACA_SECRET_KEY = os.environ.get("ALPACA_SECRET_KEY", "")
ALPACA_BASE_URL = "https://paper-api.alpaca.markets"  # paper trading

# Coinbase
COINBASE_API_KEY = os.environ.get("COINBASE_API_KEY", "")
COINBASE_API_SECRET = os.environ.get("COINBASE_API_SECRET", "")

# IBKR (when ready)
IBKR_HOST = "127.0.0.1"
IBKR_PORT = 7497  # paper: 7497, live: 7496
IBKR_CLIENT_ID = 1

# Spawner settings
TOTAL_BANKROLL = 100.00
MAX_BOTS = 20
MIN_BOT_ALLOCATION = 5.00  # minimum $ per bot
REAPER_INTERVAL_MINUTES = 60  # check performance every hour
BOTTOM_KILL_PERCENT = 0.25  # kill bottom 25% each cycle (of eligible bots only)
MIN_TRADES_BEFORE_JUDGE = 50  # minimum trades before a bot can be reaped
MAX_DRAWDOWN_KILL = 0.80  # kill immediately if bot loses 80% of allocation (no matter what)
