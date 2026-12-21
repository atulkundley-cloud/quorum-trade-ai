from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.db.session import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    username = Column(String(100), unique=True, nullable=False, index=True)
    full_name = Column(String(150), nullable=True)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), default="TRADER", nullable=False)  # SUPER_ADMIN | TRADER | SUPPORT
    is_active = Column(Boolean, default=True, nullable=False)
    is_admin = Column(Boolean, default=False, nullable=False)
    is_suspended = Column(Boolean, default=False, nullable=False)
    email_verified = Column(Boolean, default=False, nullable=False)
    real_trading_allowed = Column(Boolean, default=True, nullable=False)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    reset_token_hash = Column(String(128), nullable=True)
    reset_token_expires = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    settings = relationship("UserSettings", back_populates="user", uselist=False, cascade="all, delete-orphan")
    risk_config = relationship("RiskConfiguration", back_populates="user", uselist=False, cascade="all, delete-orphan")


class UserSettings(Base):
    __tablename__ = "user_settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    project_name = Column(String(100), default="QuorumTrade AI", nullable=False)
    active_market = Column(String(20), default="CRYPTO", nullable=False)  # INDIAN | FOREX | CRYPTO
    market_selected = Column(Boolean, default=False, nullable=False)
    enabled_markets = Column(JSON, default=lambda: ["INDIAN", "FOREX", "CRYPTO"], nullable=False)
    market_preferences = Column(JSON, default=dict, nullable=False)
    selected_wallet = Column(String(20), default="DEMO", nullable=False)  # DEMO | BINANCE
    trading_mode = Column(String(20), default="PAPER", nullable=False)  # PAPER | BACKTEST | LIVE
    live_trading_enabled = Column(Boolean, default=False, nullable=False)
    live_checks_completed = Column(Boolean, default=False, nullable=False)
    bot_status = Column(String(30), default="PAUSED", nullable=False)  # RUNNING | PAUSED | STOPPED | EMERGENCY_STOP
    new_trades_blocked = Column(Boolean, default=False, nullable=False)
    supported_pairs = Column(JSON, default=lambda: ["BTCUSDT", "ETHUSDT", "SOLUSDT"], nullable=False)
    auto_scan_all_market = Column(Boolean, default=True, nullable=False)
    primary_timeframe = Column(String(10), default="1m", nullable=False)
    strategy_enabled = Column(Boolean, default=True, nullable=False)
    custom_ai_instructions = Column(Text, nullable=True)
    usdt_inr_rate = Column(Float, default=85.0, nullable=False)
    usdt_inr_source = Column(String(50), default="manual_verified", nullable=False)
    telegram_enabled = Column(Boolean, default=False, nullable=False)
    telegram_chat_id = Column(String(100), nullable=True)
    encrypted_telegram_bot_token = Column(Text, nullable=True)
    email_notifications_enabled = Column(Boolean, default=False, nullable=False)
    notification_email = Column(String(255), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = relationship("User", back_populates="settings")


class BinanceConnection(Base):
    __tablename__ = "binance_connections"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    environment = Column(String(20), default="testnet", nullable=False)  # testnet | live
    encrypted_api_key = Column(Text, nullable=False)
    encrypted_api_secret = Column(Text, nullable=False)
    key_mask = Column(String(32), nullable=False)
    permissions_verified = Column(Boolean, default=False, nullable=False)
    withdrawal_disabled_verified = Column(Boolean, default=False, nullable=False)
    ip_restricted = Column(Boolean, default=False, nullable=False)
    status = Column(String(30), default="DISCONNECTED", nullable=False)  # CONNECTED | DISCONNECTED | ERROR
    last_checked_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "environment", name="uq_binance_user_env"),)


class AIProvider(Base):
    __tablename__ = "ai_providers"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_key = Column(String(30), nullable=False)  # gemini | deepseek | openai | anthropic
    display_name = Column(String(80), nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)
    encrypted_api_key = Column(Text, nullable=True)
    key_mask = Column(String(32), default="", nullable=False)
    status = Column(String(30), default="UNCONFIGURED", nullable=False)  # CONNECTED | UNCONFIGURED | ERROR
    last_checked_at = Column(DateTime(timezone=True), nullable=True)
    last_latency_ms = Column(Float, nullable=True)
    total_calls = Column(Integer, default=0, nullable=False)
    total_errors = Column(Integer, default=0, nullable=False)
    last_error = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    models = relationship("AIModelConfig", back_populates="provider", cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("user_id", "provider_key", name="uq_ai_provider_user_key"),)


class AIModelConfig(Base):
    __tablename__ = "ai_model_configs"

    id = Column(Integer, primary_key=True, index=True)
    provider_id = Column(Integer, ForeignKey("ai_providers.id", ondelete="CASCADE"), nullable=False, index=True)
    model_name = Column(String(100), nullable=False)
    timeout_seconds = Column(Integer, default=15, nullable=False)
    max_retries = Column(Integer, default=1, nullable=False)
    temperature = Column(Float, default=0.1, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    provider = relationship("AIProvider", back_populates="models")


class MarketDataReference(Base):
    __tablename__ = "market_data_references"

    id = Column(Integer, primary_key=True, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    timeframe = Column(String(10), nullable=False)
    candle_open_time = Column(DateTime(timezone=True), nullable=False)
    candle_close_time = Column(DateTime(timezone=True), nullable=False)
    open_price = Column(Float, nullable=False)
    high_price = Column(Float, nullable=False)
    low_price = Column(Float, nullable=False)
    close_price = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)
    indicators_json = Column(JSON, nullable=False)
    snapshot_hash = Column(String(64), nullable=False, index=True)
    fetched_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIAnalysis(Base):
    __tablename__ = "ai_analyses"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    market_type = Column(String(20), default="CRYPTO", nullable=False, index=True)  # INDIAN | FOREX | CRYPTO
    market_data_ref_id = Column(Integer, ForeignKey("market_data_references.id", ondelete="SET NULL"), nullable=True)
    provider_key = Column(String(30), nullable=False, index=True)
    model_name = Column(String(100), nullable=False)
    symbol = Column(String(20), nullable=False, index=True)
    decision = Column(String(20), nullable=False)  # BUY | SELL | NO_TRADE
    confidence = Column(Float, default=0.0, nullable=False)
    market_trend = Column(String(30), default="SIDEWAYS", nullable=False)
    technical_analysis = Column(Text, default="", nullable=False)
    entry_price = Column(Float, nullable=True)
    suggested_stop_loss = Column(Float, nullable=True)
    suggested_take_profit = Column(Float, nullable=True)
    risk_to_reward_ratio = Column(Float, nullable=True)
    supporting_reasons = Column(JSON, default=list, nullable=False)
    reasons_to_avoid = Column(JSON, default=list, nullable=False)
    response_time_ms = Column(Float, default=0.0, nullable=False)
    status = Column(String(20), default="OK", nullable=False)  # OK | ERROR | TIMEOUT | INVALID
    error_message = Column(Text, nullable=True)
    market_data_timestamp = Column(DateTime(timezone=True), nullable=False)
    analysis_timestamp = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class AIConsensus(Base):
    __tablename__ = "ai_consensus"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    market_type = Column(String(20), default="CRYPTO", nullable=False, index=True)  # INDIAN | FOREX | CRYPTO
    market_data_ref_id = Column(Integer, ForeignKey("market_data_references.id", ondelete="SET NULL"), nullable=True)
    symbol = Column(String(20), nullable=False, index=True)
    timeframe = Column(String(10), nullable=False)
    final_decision = Column(String(20), nullable=False)  # BUY | SELL | NO_TRADE
    unanimous = Column(Boolean, default=False, nullable=False)
    agreement_count = Column(Integer, default=0, nullable=False)
    approved_for_risk = Column(Boolean, default=False, nullable=False)
    rejection_reason = Column(Text, nullable=True)
    min_confidence_used = Column(Float, default=70.0, nullable=False)
    snapshot_hash = Column(String(64), nullable=False, index=True)
    gemini_decision = Column(String(20), nullable=False)
    deepseek_decision = Column(String(20), nullable=False)
    openai_decision = Column(String(20), nullable=False)
    anthropic_decision = Column(String(20), nullable=False)
    meta_decision = Column(String(20), default="NO_TRADE", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class Strategy(Base):
    __tablename__ = "strategies"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    description = Column(Text, default="", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    versions = relationship("StrategyVersion", back_populates="strategy", cascade="all, delete-orphan")


class StrategyVersion(Base):
    __tablename__ = "strategy_versions"

    id = Column(Integer, primary_key=True, index=True)
    strategy_id = Column(Integer, ForeignKey("strategies.id", ondelete="CASCADE"), nullable=False)
    version = Column(String(30), nullable=False)
    config_json = Column(JSON, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    strategy = relationship("Strategy", back_populates="versions")


class TradingSignal(Base):
    __tablename__ = "trading_signals"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    consensus_id = Column(Integer, ForeignKey("ai_consensus.id", ondelete="SET NULL"), nullable=True)
    strategy_version_id = Column(Integer, ForeignKey("strategy_versions.id", ondelete="SET NULL"), nullable=True)
    symbol = Column(String(20), nullable=False, index=True)
    direction = Column(String(20), nullable=False)  # BUY | SELL | NO_TRADE
    strategy_approved = Column(Boolean, default=False, nullable=False)
    risk_approved = Column(Boolean, default=False, nullable=False)
    rejection_reason = Column(Text, nullable=True)
    indicators_summary = Column(JSON, default=dict, nullable=False)
    net_rr_ratio = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class RiskConfiguration(Base):
    __tablename__ = "risk_configurations"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)

    # A. Capital Management
    starting_capital_inr = Column(Float, default=10000.0, nullable=False)
    trading_capital_inr = Column(Float, default=10000.0, nullable=False)
    max_capital_utilisation_pct = Column(Float, default=70.0, nullable=False)
    max_deploy_amount_inr = Column(Float, default=7000.0, nullable=False)
    min_reserve_balance_inr = Column(Float, default=3000.0, nullable=False)
    allocation_mode = Column(String(20), default="dynamic", nullable=False)  # fixed | dynamic
    profit_compounding = Column(Boolean, default=False, nullable=False)
    max_allocation_per_trade_pct = Column(Float, default=35.0, nullable=False)

    # B. Loss Management
    max_loss_per_trade_pct = Column(Float, default=0.5, nullable=False)
    max_daily_loss_pct = Column(Float, default=2.0, nullable=False)
    max_weekly_loss_pct = Column(Float, default=5.0, nullable=False)
    max_monthly_loss_pct = Column(Float, default=10.0, nullable=False)
    max_consecutive_losses = Column(Integer, default=3, nullable=False)
    auto_pause_on_loss_limit = Column(Boolean, default=True, nullable=False)
    emergency_stop_active = Column(Boolean, default=False, nullable=False)

    # C. Trade Management
    max_trades_per_day = Column(Integer, default=5, nullable=False)
    max_open_positions = Column(Integer, default=2, nullable=False)
    max_trades_per_pair = Column(Integer, default=3, nullable=False)
    min_time_between_trades_sec = Column(Integer, default=120, nullable=False)
    min_confidence_threshold = Column(Float, default=70.0, nullable=False)
    min_reward_to_risk = Column(Float, default=1.5, nullable=False)
    max_slippage_pct = Column(Float, default=0.15, nullable=False)
    max_fees_pct = Column(Float, default=0.20, nullable=False)

    # D. Stop Loss and Take Profit
    auto_stop_loss = Column(Boolean, default=True, nullable=False)
    auto_take_profit = Column(Boolean, default=True, nullable=False)
    atr_stop_loss_multiplier = Column(Float, default=1.5, nullable=False)
    trailing_stop_enabled = Column(Boolean, default=False, nullable=False)
    trailing_stop_pct = Column(Float, default=1.0, nullable=False)
    break_even_enabled = Column(Boolean, default=True, nullable=False)
    break_even_trigger_r = Column(Float, default=1.0, nullable=False)

    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    user = relationship("User", back_populates="risk_config")


class Position(Base):
    __tablename__ = "positions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    market_type = Column(String(20), default="CRYPTO", nullable=False, index=True)
    mode = Column(String(20), nullable=False, index=True)  # PAPER | LIVE
    symbol = Column(String(20), nullable=False, index=True)
    side = Column(String(10), default="BUY", nullable=False)
    status = Column(String(20), default="OPEN", nullable=False, index=True)  # OPEN | CLOSED
    quantity = Column(Float, nullable=False)
    entry_price = Column(Float, nullable=False)
    current_price = Column(Float, nullable=False)
    stop_loss_price = Column(Float, nullable=False)
    take_profit_price = Column(Float, nullable=False)
    trailing_stop_price = Column(Float, nullable=True)
    break_even_moved = Column(Boolean, default=False, nullable=False)
    protective_sl_order_id = Column(String(100), nullable=True)
    protective_tp_order_id = Column(String(100), nullable=True)
    unrealised_pnl_usdt = Column(Float, default=0.0, nullable=False)
    unrealised_pnl_inr = Column(Float, default=0.0, nullable=False)
    consensus_id = Column(Integer, ForeignKey("ai_consensus.id", ondelete="SET NULL"), nullable=True)
    opened_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    closed_at = Column(DateTime(timezone=True), nullable=True)


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    market_type = Column(String(20), default="CRYPTO", nullable=False, index=True)
    position_id = Column(Integer, ForeignKey("positions.id", ondelete="SET NULL"), nullable=True)
    consensus_id = Column(Integer, ForeignKey("ai_consensus.id", ondelete="SET NULL"), nullable=True)
    mode = Column(String(20), nullable=False, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    side = Column(String(10), nullable=False)  # BUY | SELL
    order_type = Column(String(30), nullable=False)  # MARKET | LIMIT | STOP_LOSS_LIMIT | TAKE_PROFIT_LIMIT
    status = Column(String(25), default="NEW", nullable=False, index=True)
    client_order_id = Column(String(64), unique=True, nullable=False, index=True)
    exchange_order_id = Column(String(100), nullable=True, index=True)
    requested_qty = Column(Float, nullable=False)
    executed_qty = Column(Float, default=0.0, nullable=False)
    requested_price = Column(Float, nullable=True)
    avg_fill_price = Column(Float, nullable=True)
    stop_price = Column(Float, nullable=True)
    take_profit_price = Column(Float, nullable=True)
    commission = Column(Float, default=0.0, nullable=False)
    commission_asset = Column(String(20), default="USDT", nullable=False)
    slippage_pct = Column(Float, default=0.0, nullable=False)
    raw_response_json = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    fills = relationship("OrderFill", back_populates="order", cascade="all, delete-orphan")


class OrderFill(Base):
    __tablename__ = "order_fills"

    id = Column(Integer, primary_key=True, index=True)
    order_id = Column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    exchange_trade_id = Column(String(100), nullable=True)
    price = Column(Float, nullable=False)
    qty = Column(Float, nullable=False)
    commission = Column(Float, default=0.0, nullable=False)
    commission_asset = Column(String(20), default="USDT", nullable=False)
    filled_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    order = relationship("Order", back_populates="fills")


class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    market_type = Column(String(20), default="CRYPTO", nullable=False, index=True)
    position_id = Column(Integer, ForeignKey("positions.id", ondelete="SET NULL"), nullable=True)
    consensus_id = Column(Integer, ForeignKey("ai_consensus.id", ondelete="SET NULL"), nullable=True)
    strategy_version_id = Column(Integer, ForeignKey("strategy_versions.id", ondelete="SET NULL"), nullable=True)
    mode = Column(String(20), nullable=False, index=True)
    symbol = Column(String(20), nullable=False, index=True)
    side = Column(String(10), nullable=False)
    entry_price = Column(Float, nullable=False)
    exit_price = Column(Float, nullable=False)
    quantity = Column(Float, nullable=False)
    stop_loss = Column(Float, nullable=False)
    take_profit = Column(Float, nullable=False)
    entry_time = Column(DateTime(timezone=True), nullable=False)
    exit_time = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    fees_usdt = Column(Float, default=0.0, nullable=False)
    fees_inr = Column(Float, default=0.0, nullable=False)
    slippage_pct = Column(Float, default=0.0, nullable=False)
    gross_pnl_usdt = Column(Float, nullable=False)
    gross_pnl_inr = Column(Float, nullable=False)
    net_pnl_usdt = Column(Float, nullable=False)
    net_pnl_inr = Column(Float, nullable=False)
    r_multiple = Column(Float, default=0.0, nullable=False)
    ai_consensus_summary = Column(String(100), default="4/4 UNANIMOUS", nullable=False)
    individual_decisions_json = Column(JSON, default=dict, nullable=False)
    execution_status = Column(String(30), default="CLOSED", nullable=False)


class PnLRecord(Base):
    __tablename__ = "pnl_records"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    mode = Column(String(20), nullable=False)
    period_type = Column(String(20), nullable=False)  # DAILY | WEEKLY | MONTHLY
    period_key = Column(String(20), nullable=False)
    realised_pnl_usdt = Column(Float, default=0.0, nullable=False)
    realised_pnl_inr = Column(Float, default=0.0, nullable=False)
    unrealised_pnl_usdt = Column(Float, default=0.0, nullable=False)
    unrealised_pnl_inr = Column(Float, default=0.0, nullable=False)
    fees_usdt = Column(Float, default=0.0, nullable=False)
    trades_count = Column(Integer, default=0, nullable=False)
    wins_count = Column(Integer, default=0, nullable=False)
    losses_count = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("user_id", "mode", "period_type", "period_key", name="uq_pnl_period"),)


class DailyRiskStatistic(Base):
    __tablename__ = "daily_risk_statistics"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    date_key = Column(String(10), nullable=False)  # YYYY-MM-DD
    mode = Column(String(20), nullable=False)
    trades_count = Column(Integer, default=0, nullable=False)
    pair_trades_json = Column(JSON, default=dict, nullable=False)
    realised_loss_inr = Column(Float, default=0.0, nullable=False)
    consecutive_losses = Column(Integer, default=0, nullable=False)
    capital_used_inr = Column(Float, default=0.0, nullable=False)
    loss_limit_hit = Column(Boolean, default=False, nullable=False)
    paused_reason = Column(Text, nullable=True)

    __table_args__ = (UniqueConstraint("user_id", "date_key", "mode", name="uq_daily_risk_user_date_mode"),)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_type = Column(String(50), nullable=False, index=True)
    severity = Column(String(20), default="INFO", nullable=False)  # INFO | WARNING | CRITICAL
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    channel = Column(String(30), default="IN_APP", nullable=False)
    is_read = Column(Boolean, default=False, nullable=False)
    delivered = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action = Column(String(100), nullable=False, index=True)
    resource_type = Column(String(50), nullable=False)
    resource_id = Column(String(100), nullable=True)
    details_json = Column(JSON, default=dict, nullable=False)
    ip_address = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class SystemLog(Base):
    __tablename__ = "system_logs"

    id = Column(Integer, primary_key=True, index=True)
    level = Column(String(20), default="INFO", nullable=False, index=True)
    component = Column(String(50), nullable=False, index=True)
    message = Column(Text, nullable=False)
    details_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class WorkerHealth(Base):
    __tablename__ = "worker_health"

    id = Column(Integer, primary_key=True, index=True)
    worker_name = Column(String(50), unique=True, nullable=False)
    status = Column(String(30), default="STOPPED", nullable=False)
    last_heartbeat = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    binance_ws_connected = Column(Boolean, default=False, nullable=False)
    binance_rest_ok = Column(Boolean, default=False, nullable=False)
    db_ok = Column(Boolean, default=True, nullable=False)
    market_data_fresh = Column(Boolean, default=False, nullable=False)
    active_mode = Column(String(20), default="PAPER", nullable=False)
    details_json = Column(JSON, default=dict, nullable=False)


class BacktestResult(Base):
    __tablename__ = "backtest_results"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    market_type = Column(String(20), default="CRYPTO", nullable=False, index=True)
    symbol = Column(String(20), nullable=False)
    timeframe = Column(String(10), nullable=False)
    start_time = Column(DateTime(timezone=True), nullable=False)
    end_time = Column(DateTime(timezone=True), nullable=False)
    initial_capital_inr = Column(Float, nullable=False)
    final_capital_inr = Column(Float, nullable=False)
    net_pnl_inr = Column(Float, nullable=False)
    total_trades = Column(Integer, nullable=False)
    winning_trades = Column(Integer, nullable=False)
    losing_trades = Column(Integer, nullable=False)
    win_rate = Column(Float, nullable=False)
    max_drawdown_pct = Column(Float, nullable=False)
    profit_factor = Column(Float, nullable=False)
    avg_r_multiple = Column(Float, nullable=False)
    total_fees_inr = Column(Float, nullable=False)
    config_json = Column(JSON, default=dict, nullable=False)
    trades_json = Column(JSON, default=list, nullable=False)
    equity_curve_json = Column(JSON, default=list, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)


class PaperTradingRecord(Base):
    __tablename__ = "paper_trading_records"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    usdt_balance = Column(Float, default=117.65, nullable=False)  # ~10,000 INR at 85 INR/USDT
    initial_usdt_balance = Column(Float, default=117.65, nullable=False)
    realised_pnl_usdt = Column(Float, default=0.0, nullable=False)
    fees_paid_usdt = Column(Float, default=0.0, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class SubscriptionPlan(Base):
    __tablename__ = "subscription_plans"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String(30), unique=True, nullable=False)  # FREE_DEMO | BASIC | PRO | CUSTOM
    name = Column(String(80), nullable=False)
    monthly_price_inr = Column(Float, default=0.0, nullable=False)
    yearly_price_inr = Column(Float, default=0.0, nullable=False)
    max_daily_trades = Column(Integer, default=5, nullable=False)
    max_capital_inr = Column(Float, default=10000.0, nullable=False)
    max_ai_analyses_per_day = Column(Integer, default=100, nullable=False)
    demo_access = Column(Boolean, default=True, nullable=False)
    real_trading_eligible = Column(Boolean, default=False, nullable=False)
    allowed_pairs = Column(JSON, default=lambda: ["BTCUSDT", "ETHUSDT", "SOLUSDT"], nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class UserSubscription(Base):
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    plan_id = Column(Integer, ForeignKey("subscription_plans.id"), nullable=False)
    status = Column(String(20), default="ACTIVE", nullable=False)  # ACTIVE | EXPIRED | CANCELLED
    starts_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    plan = relationship("SubscriptionPlan")


class PaymentRecord(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    plan_id = Column(Integer, ForeignKey("subscription_plans.id"), nullable=False)
    amount_inr = Column(Float, nullable=False)
    currency = Column(String(10), default="INR", nullable=False)
    provider = Column(String(30), default="manual_verified", nullable=False)
    provider_payment_id = Column(String(120), nullable=True)
    status = Column(String(20), default="PENDING", nullable=False)  # PENDING | VERIFIED | FAILED
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class GlobalTradingSettings(Base):
    __tablename__ = "global_trading_settings"

    id = Column(Integer, primary_key=True, index=True)
    max_global_risk_per_trade_pct = Column(Float, default=2.0, nullable=False)
    max_global_daily_loss_pct = Column(Float, default=5.0, nullable=False)
    max_global_concurrent_positions = Column(Integer, default=5, nullable=False)
    max_global_daily_trades = Column(Integer, default=25, nullable=False)
    global_trading_paused = Column(Boolean, default=False, nullable=False)
    global_kill_switch = Column(Boolean, default=False, nullable=False)
    allowed_timeframes = Column(JSON, default=lambda: ["1m", "5m", "15m"], nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class GlobalAIProvider(Base):
    __tablename__ = "global_ai_providers"

    id = Column(Integer, primary_key=True, index=True)
    provider_key = Column(String(30), unique=True, nullable=False)
    display_name = Column(String(80), nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)
    encrypted_api_key = Column(Text, nullable=True)
    key_mask = Column(String(32), default="", nullable=False)
    model_name = Column(String(100), nullable=False)
    status = Column(String(30), default="UNCONFIGURED", nullable=False)
    total_calls = Column(Integer, default=0, nullable=False)
    total_tokens_est = Column(Integer, default=0, nullable=False)
    estimated_cost_usd = Column(Float, default=0.0, nullable=False)
    last_error = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class MarketPaperAccount(Base):
    __tablename__ = "market_paper_accounts"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    market_type = Column(String(20), nullable=False, index=True)  # INDIAN | FOREX | CRYPTO
    currency = Column(String(10), default="INR", nullable=False)  # INR | USD | USDT
    balance = Column(Float, default=100000.0, nullable=False)
    initial_balance = Column(Float, default=100000.0, nullable=False)
    realised_pnl = Column(Float, default=0.0, nullable=False)
    fees_paid = Column(Float, default=0.0, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class GlobalMarketConfig(Base):
    __tablename__ = "global_market_configs"

    id = Column(Integer, primary_key=True, index=True)
    market_type = Column(String(20), unique=True, nullable=False)  # INDIAN | FOREX | CRYPTO
    display_name = Column(String(80), nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)
    provider_name = Column(String(60), default="default", nullable=False)
    supported_instruments = Column(JSON, default=list, nullable=False)
    scoring_weights = Column(JSON, default=dict, nullable=False)
    risk_overrides = Column(JSON, default=dict, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


Index("ix_orders_user_status", Order.user_id, Order.status)
Index("ix_trades_user_symbol", Trade.user_id, Trade.symbol)
Index("ix_market_paper_user_mkt", MarketPaperAccount.user_id, MarketPaperAccount.market_type, unique=True)
