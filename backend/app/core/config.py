from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized application settings. Branding and secrets are configurable via env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env.local", ".env.local"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Configurable Project Branding
    APP_NAME: str = "QuorumTrade AI"
    APP_TAGLINE: str = "Multi-AI Unanimous Spot Trading Terminal"
    APP_VERSION: str = "1.0.0"
    ENVIRONMENT: str = "development"

    # Security & Auth
    SECRET_KEY: str = "change-me-in-production-use-64-char-random-string"
    ENCRYPTION_KEY: str = ""  # 32-byte URL-safe base64 Fernet key
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Database (Neon PostgreSQL in production; local SQLite fallback for quick dev/test)
    DATABASE_URL: str = "sqlite:///./quorumtrade_dev.db"
    DATABASE_URL_UNPOOLED: str = ""

    # Binance Spot URLs
    BINANCE_LIVE_BASE_URL: str = "https://api.binance.com"
    BINANCE_TESTNET_BASE_URL: str = "https://testnet.binance.vision"
    BINANCE_WS_LIVE_URL: str = "wss://stream.binance.com:9443/ws"
    BINANCE_WS_TESTNET_URL: str = "wss://stream.testnet.binance.vision/ws"

    # Worker & Market Data
    WORKER_POLL_INTERVAL_SECONDS: int = 15
    MARKET_DATA_MAX_STALE_SECONDS: int = 90
    DEFAULT_SYMBOLS: str = "BTCUSDT,ETHUSDT,SOLUSDT"
    DEFAULT_TIMEFRAME: str = "1m"

    # Default Risk & Capital Settings (INR-denominated)
    DEFAULT_STARTING_CAPITAL_INR: float = 10000.0
    DEFAULT_MAX_RISK_PER_TRADE_PCT: float = 0.5
    DEFAULT_MAX_DAILY_LOSS_PCT: float = 2.0
    DEFAULT_MAX_WEEKLY_LOSS_PCT: float = 5.0
    DEFAULT_MAX_MONTHLY_LOSS_PCT: float = 10.0
    DEFAULT_MAX_CAPITAL_UTILISATION_PCT: float = 70.0
    DEFAULT_MAX_TRADES_PER_DAY: int = 5
    DEFAULT_MAX_CONCURRENT_POSITIONS: int = 2
    DEFAULT_MIN_REWARD_TO_RISK: float = 1.5
    DEFAULT_MIN_AI_CONFIDENCE: float = 70.0

    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = 120

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def default_symbols_list(self) -> List[str]:
        return [s.strip().upper() for s in self.DEFAULT_SYMBOLS.split(",") if s.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
