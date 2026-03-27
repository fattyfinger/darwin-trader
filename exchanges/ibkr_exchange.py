"""Interactive Brokers exchange — everything: stocks, options, futures, forex."""

from ib_insync import IB, Stock, MarketOrder, Forex
from .base import Exchange
from config import IBKR_HOST, IBKR_PORT, IBKR_CLIENT_ID


class IBKRExchange(Exchange):
    def __init__(self):
        self.ib = IB()
        self.ib.connect(IBKR_HOST, IBKR_PORT, clientId=IBKR_CLIENT_ID)

    def _contract(self, symbol: str):
        # Simple heuristic: if it looks like forex (3+3), treat as forex
        if "/" in symbol:
            pair = symbol.split("/")
            return Forex(pair[0] + pair[1])
        return Stock(symbol, "SMART", "USD")

    def buy(self, symbol: str, amount_usd: float) -> dict:
        contract = self._contract(symbol)
        self.ib.qualifyContracts(contract)
        price = self.get_price(symbol)
        qty = max(1, int(amount_usd / price))
        order = MarketOrder("BUY", qty)
        trade = self.ib.placeOrder(contract, order)
        return {"id": trade.order.orderId, "symbol": symbol, "side": "buy", "amount": amount_usd}

    def sell(self, symbol: str, amount_usd: float) -> dict:
        contract = self._contract(symbol)
        self.ib.qualifyContracts(contract)
        price = self.get_price(symbol)
        qty = max(1, int(amount_usd / price))
        order = MarketOrder("SELL", qty)
        trade = self.ib.placeOrder(contract, order)
        return {"id": trade.order.orderId, "symbol": symbol, "side": "sell", "amount": amount_usd}

    def get_position(self, symbol: str) -> float:
        positions = self.ib.positions()
        for pos in positions:
            if pos.contract.symbol == symbol:
                return float(pos.avgCost * pos.position)
        return 0.0

    def get_balance(self) -> float:
        account_values = self.ib.accountValues()
        for av in account_values:
            if av.tag == "CashBalance" and av.currency == "USD":
                return float(av.value)
        return 0.0

    def get_price(self, symbol: str) -> float:
        contract = self._contract(symbol)
        self.ib.qualifyContracts(contract)
        ticker = self.ib.reqMktData(contract)
        self.ib.sleep(2)
        return float(ticker.marketPrice())
