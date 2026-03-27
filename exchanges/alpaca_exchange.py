"""Alpaca exchange — US equities, paper + live."""

import alpaca_trade_api as tradeapi
from .base import Exchange
from config import ALPACA_API_KEY, ALPACA_SECRET_KEY, ALPACA_BASE_URL


class AlpacaExchange(Exchange):
    def __init__(self):
        self.api = tradeapi.REST(
            ALPACA_API_KEY,
            ALPACA_SECRET_KEY,
            ALPACA_BASE_URL,
            api_version="v2"
        )

    def buy(self, symbol: str, amount_usd: float) -> dict:
        price = self.get_price(symbol)
        qty = int(amount_usd / price)
        if qty < 1:
            # Use fractional shares
            order = self.api.submit_order(
                symbol=symbol,
                notional=round(amount_usd, 2),
                side="buy",
                type="market",
                time_in_force="day"
            )
        else:
            order = self.api.submit_order(
                symbol=symbol,
                qty=qty,
                side="buy",
                type="market",
                time_in_force="day"
            )
        return {"id": order.id, "symbol": symbol, "side": "buy", "amount": amount_usd}

    def sell(self, symbol: str, amount_usd: float) -> dict:
        price = self.get_price(symbol)
        qty = int(amount_usd / price)
        if qty < 1:
            order = self.api.submit_order(
                symbol=symbol,
                notional=round(amount_usd, 2),
                side="sell",
                type="market",
                time_in_force="day"
            )
        else:
            order = self.api.submit_order(
                symbol=symbol,
                qty=qty,
                side="sell",
                type="market",
                time_in_force="day"
            )
        return {"id": order.id, "symbol": symbol, "side": "sell", "amount": amount_usd}

    def get_position(self, symbol: str) -> float:
        try:
            pos = self.api.get_position(symbol)
            return float(pos.market_value)
        except Exception:
            return 0.0

    def get_balance(self) -> float:
        account = self.api.get_account()
        return float(account.cash)

    def get_price(self, symbol: str) -> float:
        quote = self.api.get_latest_quote(symbol)
        return float(quote.ap)  # ask price
