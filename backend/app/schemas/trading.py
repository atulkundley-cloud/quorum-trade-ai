from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator


# --- Auth ---
class UserCreate(BaseModel):
    email: EmailStr
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)
    full_name: Optional[str] = None


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: int
    email: str
    username: str
    full_name: Optional[str]
    role: str = "TRADER"
    is_active: bool
    is_admin: bool
    is_suspended: bool = False
    email_verified: bool = False
    real_trading_allowed: bool = True
    created_at: datetime

    model_config = {"from_attributes": True}


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    email: EmailStr
    token: str = Field(min_length=6)
    new_password: str = Field(min_length=8, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# --- AI Analysis & Consensus ---
DecisionType = Literal["BUY", "SELL", "NO_TRADE"]


class AIAnalysisOutput(BaseModel):
    """Strict structured output required from each of the 4 AI models."""
    trading_pair: str
    decision: DecisionType
    confidence: float = Field(ge=0.0, le=100.0)
    market_trend: Literal["BULLISH", "BEARISH", "SIDEWAYS"]
    technical_analysis: str
    entry_price: Optional[float] = None
    suggested_stop_loss: Optional[float] = None
    suggested_take_profit: Optional[float] = None
    risk_to_reward_ratio: Optional[float] = None
    supporting_reasons: List[str] = Field(default_factory=list)
    reasons_to_avoid: List[str] = Field(default_factory=list)
    market_data_timestamp: datetime
    analysis_timestamp: datetime

    @field_validator("decision", mode="before")
    @classmethod
    def normalize_decision(cls, v: Any) -> str:
        s = str(v).strip().upper().replace(" ", "_")
        if s in ("BUY", "SELL", "NO_TRADE"):
            return s
        return "NO_TRADE"


class AIProviderUpdate(BaseModel):
    enabled: Optional[bool] = None
    api_key: Optional[str] = None
    model_name: Optional[str] = None
    timeout_seconds: Optional[int] = Field(default=None, ge=3, le=60)
    max_retries: Optional[int] = Field(default=None, ge=0, le=5)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class AIProviderResponse(BaseModel):
    id: int
    provider_key: str
    display_name: str
    enabled: bool
    has_api_key: bool
    key_mask: str
    status: str
    model_name: str
    timeout_seconds: int
    max_retries: int
    temperature: float
    last_latency_ms: Optional[float]
    total_calls: int
    total_errors: int
    last_error: Optional[str]
    last_checked_at: Optional[datetime]


# --- Binance ---
class BinanceConnectionCreate(BaseModel):
    environment: Literal["testnet", "live"] = "testnet"
    api_key: str = Field(min_length=10)
    api_secret: str = Field(min_length=10)
    ip_restricted: bool = False


class BinanceConnectionResponse(BaseModel):
    id: int
    environment: str
    key_mask: str
    permissions_verified: bool
    withdrawal_disabled_verified: bool
    ip_restricted: bool
    status: str
    last_checked_at: Optional[datetime]
    last_error: Optional[str]


# --- Settings & Risk ---
class TradingSettingsUpdate(BaseModel):
    project_name: Optional[str] = None
    trading_mode: Optional[Literal["PAPER", "BACKTEST", "LIVE"]] = None
    supported_pairs: Optional[List[str]] = None
    auto_scan_all_market: Optional[bool] = None
    primary_timeframe: Optional[Literal["1m", "3m", "5m", "15m"]] = None
    strategy_enabled: Optional[bool] = None
    custom_ai_instructions: Optional[str] = Field(default=None, max_length=2000)
    usdt_inr_rate: Optional[float] = Field(default=None, gt=0)
    telegram_enabled: Optional[bool] = None
    telegram_chat_id: Optional[str] = None
    telegram_bot_token: Optional[str] = None
    email_notifications_enabled: Optional[bool] = None
    notification_email: Optional[str] = None


class RiskConfigUpdate(BaseModel):
    starting_capital_inr: Optional[float] = Field(default=None, gt=0)
    trading_capital_inr: Optional[float] = Field(default=None, gt=0)
    max_capital_utilisation_pct: Optional[float] = Field(default=None, gt=0, le=100)
    allocation_mode: Optional[Literal["fixed", "dynamic"]] = None
    profit_compounding: Optional[bool] = None
    max_allocation_per_trade_pct: Optional[float] = Field(default=None, gt=0, le=100)
    max_loss_per_trade_pct: Optional[float] = Field(default=None, gt=0, le=20)
    max_daily_loss_pct: Optional[float] = Field(default=None, gt=0, le=50)
    max_weekly_loss_pct: Optional[float] = Field(default=None, gt=0, le=100)
    max_monthly_loss_pct: Optional[float] = Field(default=None, gt=0, le=100)
    max_consecutive_losses: Optional[int] = Field(default=None, ge=1, le=20)
    auto_pause_on_loss_limit: Optional[bool] = None
    max_trades_per_day: Optional[int] = Field(default=None, ge=1, le=100)
    max_open_positions: Optional[int] = Field(default=None, ge=1, le=20)
    max_trades_per_pair: Optional[int] = Field(default=None, ge=1, le=50)
    min_time_between_trades_sec: Optional[int] = Field(default=None, ge=0, le=86400)
    min_confidence_threshold: Optional[float] = Field(default=None, ge=0, le=100)
    min_reward_to_risk: Optional[float] = Field(default=None, ge=0.5, le=20)
    max_slippage_pct: Optional[float] = Field(default=None, ge=0, le=5)
    max_fees_pct: Optional[float] = Field(default=None, ge=0, le=5)
    auto_stop_loss: Optional[bool] = None
    auto_take_profit: Optional[bool] = None
    atr_stop_loss_multiplier: Optional[float] = Field(default=None, ge=0.5, le=10)
    trailing_stop_enabled: Optional[bool] = None
    trailing_stop_pct: Optional[float] = Field(default=None, gt=0, le=20)
    break_even_enabled: Optional[bool] = None
    break_even_trigger_r: Optional[float] = Field(default=None, gt=0, le=10)


class LiveActivationRequest(BaseModel):
    confirm_capital_and_risk: bool
    confirm_spot_only_no_leverage: bool
    confirm_india_compliance_responsibility: bool


# --- Backtest ---
class BacktestRequest(BaseModel):
    symbol: str = "BTCUSDT"
    timeframe: Literal["1m", "5m", "15m"] = "1m"
    limit: int = Field(default=300, ge=100, le=1000)
    initial_capital_inr: float = Field(default=10000.0, gt=0)
    fee_pct: float = Field(default=0.1, ge=0, le=1.0)
    slippage_pct: float = Field(default=0.05, ge=0, le=1.0)
    simulate_unanimous_ai: bool = True


# --- Emergency Controls ---
class EmergencyActionRequest(BaseModel):
    action: Literal["STOP_NEW_TRADES", "PAUSE_BOT", "RESUME_BOT", "CANCEL_OPEN_ORDERS", "EMERGENCY_STOP_ALL"]
    confirm: bool = False
    reason: Optional[str] = None


class ManualOrderRequest(BaseModel):
    symbol: str = Field(min_length=3, max_length=25)
    side: Literal["BUY", "SELL"]
    amount_inr: Optional[float] = Field(default=None, gt=0)
    quantity: Optional[float] = Field(default=None, gt=0)
    stop_loss: Optional[float] = Field(default=None, gt=0)
    take_profit: Optional[float] = Field(default=None, gt=0)
    confirm_live: bool = False


class QuickRecommendRequest(BaseModel):
    symbol: str = Field(min_length=3, max_length=25)
    timeframe: Literal["1m", "3m", "5m", "15m"] = "1m"


class DemoFundRequest(BaseModel):
    action: Literal["ADD", "WITHDRAW"]
    amount: float = Field(gt=0)
    currency: Literal["INR", "USDT"] = "INR"
    reason: Optional[str] = None
