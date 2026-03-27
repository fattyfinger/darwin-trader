"""Base exchange interface. All exchanges implement this."""

from abc import ABC, abstractmethod


class Exchange(ABC):
    @abstractmethod
    def buy(self, symbol: str, amount_usd: float) -> dict:
        """Buy $amount_usd worth of symbol. Returns order info."""
        ...

    @abstractmethod
    def sell(self, symbol: str, amount_usd: float) -> dict:
        """Sell $amount_usd worth of symbol. Returns order info."""
        ...

    @abstractmethod
    def get_position(self, symbol: str) -> float:
        """Get current position value in USD."""
        ...

    @abstractmethod
    def get_balance(self) -> float:
        """Get available cash balance."""
        ...

    @abstractmethod
    def get_price(self, symbol: str) -> float:
        """Get current price of symbol."""
        ...
