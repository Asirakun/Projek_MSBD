"""The supported market registry; exchange products never come from arbitrary user input."""

from dataclasses import asdict, dataclass
from typing import Literal

Symbol = Literal["BTC", "ETH", "SOL"]


@dataclass(frozen=True)
class Asset:
    symbol: Symbol
    name: str
    binance_symbol: str
    coinbase_product: str
    color: str
    glyph: str
    demo_base: float


ASSETS = {
    "BTC": Asset("BTC", "Bitcoin", "BTCUSDT", "BTC-USD", "#f5a23c", "₿", 97_200),
    "ETH": Asset("ETH", "Ethereum", "ETHUSDT", "ETH-USD", "#9aabff", "Ξ", 3_450),
    "SOL": Asset("SOL", "Solana", "SOLUSDT", "SOL-USD", "#9adfbd", "◎", 185),
}


def asset_payloads() -> list[dict]:
    return [{key: value for key, value in asdict(asset).items() if key != "demo_base"}
            for asset in ASSETS.values()]


def resolve_product(source: str, product: str) -> Symbol:
    for asset in ASSETS.values():
        if product == (asset.binance_symbol if source == "binance" else asset.coinbase_product):
            return asset.symbol
    raise ValueError(f"Unsupported {source} product: {product}; expected BTCUSDT/BTC-USD, ETHUSDT/ETH-USD or SOLUSDT/SOL-USD")
