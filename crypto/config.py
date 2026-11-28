from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from crypto.assets import Symbol


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_mode: Literal["demo", "live"] = "demo"
    enabled_symbols: tuple[Symbol, ...] = Field(("BTC", "ETH", "SOL"), min_length=1, max_length=3)
    data_source: Literal["exchange", "simulated"] = "exchange"
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_group_version: Literal["v1", "v2"] = "v1"
    redis_url: str = "redis://localhost:6379/0"
    timescale_dsn: str = "postgresql://crypto:crypto_local_dev@localhost:5432/crypto"
    discrepancy_threshold: float = Field(0.5, gt=0, le=100, allow_inf_nan=False)
    stale_threshold_ms: int = Field(1000, ge=100, le=5000)
    alert_cooldown_seconds: int = Field(30, ge=1)
    retention_days: int = Field(7, ge=2, le=365)
    demo_db_path: str = ".data/demo.sqlite3"
    demo_interval_seconds: float = Field(0.25, ge=0.005, le=5)
    demo_seed_history: bool = True
    binance_ws_url: str = "wss://stream.binance.com:9443/ws/btcusdt@trade"
    coinbase_ws_url: str = "wss://ws-feed.exchange.coinbase.com"
    log_level: str = "INFO"

    @field_validator("enabled_symbols")
    @classmethod
    def unique_symbols(cls, symbols):
        if len(symbols) != len(set(symbols)):
            raise ValueError("Enabled symbols must be unique")
        if "BTC" not in symbols:
            raise ValueError("BTC must remain enabled for Phase 1 compatibility")
        return symbols

    @property
    def simulated(self) -> bool:
        return self.app_mode == "demo" or self.data_source == "simulated"


@lru_cache
def get_settings() -> Settings:
    return Settings()
