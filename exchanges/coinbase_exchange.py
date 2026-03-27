"""Coinbase exchange — crypto spot trading."""

from coinbase.rest import RESTClient
from .base import Exchange
from config import COINBASE_API_KEY, COINBASE_API_SECRET
import uuid


class CoinbaseExchange(Exchange):
    def __init__(self):
        self.client = RESTClient(api_key=COINBASE_API_KEY, api_secret=COINBASE_API_SECRET)

    def buy(self, symbol: str, amount_usd: float) -> dict:
        product_id = f"{symbol}-USD"
        order = self.client.market_order_buy(
            client_order_id=str(uuid.uuid4()),
            product_id=product_id,
            quote_size=str(round(amount_usd, 2))
        )
        return {"id": order["order_id"], "symbol": symbol, "side": "buy", "amount": amount_usd}

    def sell(self, symbol: str, amount_usd: float) -> dict:
        product_id = f"{symbol}-USD"
        price = self.get_price(symbol)
        base_size = amount_usd / price
        order = self.client.market_order_sell(
            client_order_id=str(uuid.uuid4()),
            product_id=product_id,
            base_size=str(round(base_size, 8))
        )
        return {"id": order["order_id"], "symbol": symbol, "side": "sell", "amount": amount_usd}

    def get_position(self, symbol: str) -> float:
        accounts = self.client.get_accounts()
        for acct in accounts["accounts"]:
            if acct["currency"] == symbol:
                bal = float(acct["available_balance"]["value"])
                if bal > 0:
                    return bal * self.get_price(symbol)
        return 0.0

    def get_balance(self) -> float:
        accounts = self.client.get_accounts()
        for acct in accounts["accounts"]:
            if acct["currency"] == "USD":
                return float(acct["available_balance"]["value"])
        return 0.0

    def get_price(self, symbol: str) -> float:
        product_id = f"{symbol}-USD"
        product = self.client.get_product(product_id)
        return float(product["price"])
