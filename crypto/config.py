from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from crypto.assets import Symbol


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Simulation must be selected explicitly; a normal startup requires the live stores.
    app_mode: Literal["demo", "live"] = "live"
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
    binance_ws_url: str = "wss://data-stream.binance.vision/ws"
    coinbase_ws_url: str = "wss://ws-feed.exchange.coinbase.com"
    exchange_ca_file: str | None = None
    exchange_dns_over_https: str | None = None
    log_level: str = "INFO"
    crosstick_login_username: str = Field("", max_length=64)
    crosstick_login_password_hash: SecretStr = SecretStr("")
    crosstick_login_session_secret: SecretStr = SecretStr("")
    mongo_uri: str = Field("mongodb://localhost:27017", repr=False)
    mongo_database: str = Field("crosstick", pattern=r'^[A-Za-z][A-Za-z0-9_]{0,62}$')
    news_provider: Literal["coindesk", "cryptopanic"] = "coindesk"
    cryptopanic_auth_token: SecretStr = SecretStr("")
    cryptopanic_plan: Literal["developer", "growth", "enterprise"] = "developer"
    news_poll_seconds: int = Field(300, ge=300, le=86400)
    cryptopanic_monthly_limit: int = Field(900, ge=1, le=1000000)
    news_retention_days: int = Field(30, ge=1, le=365)
    trade_simulator_enabled: bool = True
    trade_simulation_interval_seconds: int = Field(5, ge=1, le=3600)

    @field_validator("enabled_symbols")
    @classmethod
    def unique_symbols(cls, symbols):
        if len(symbols) != len(set(symbols)):
            raise ValueError("Enabled symbols must be unique")
        if "BTC" not in symbols:
            raise ValueError("BTC must remain enabled for Phase 1 compatibility")
        return symbols

    @field_validator("binance_ws_url", "coinbase_ws_url")
    @classmethod
    def secure_feed_url(cls, value):
        from urllib.parse import urlsplit

        url = urlsplit(value)
        if url.scheme != "wss" or not url.hostname or url.username or url.password:
            raise ValueError("Exchange feeds require a wss:// URL without credentials")
        return value

    @field_validator("exchange_dns_over_https", mode="before")
    @classmethod
    def secure_resolver(cls, value):
        if not value:
            return None
        from urllib.parse import urlsplit

        url = urlsplit(value)
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("DNS-over-HTTPS requires an https:// endpoint without credentials or query")
        return value

    @property
    def simulated(self) -> bool:
        return self.app_mode == "demo" or self.data_source == "simulated"


@lru_cache
def get_settings() -> Settings:
    return Settings()
