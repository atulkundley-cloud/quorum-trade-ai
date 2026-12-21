from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    AIModelConfig,
    AIProvider,
    GlobalAIProvider,
    GlobalMarketConfig,
    GlobalTradingSettings,
    MarketPaperAccount,
    PaperTradingRecord,
    RiskConfiguration,
    Strategy,
    StrategyVersion,
    SubscriptionPlan,
    User,
    UserSettings,
    UserSubscription,
    WorkerHealth,
)
from app.db.session import Base, migration_engine as engine

DEFAULT_AI_PROVIDERS = [
    ("gemini", "Google Gemini", "gemini-3.5-flash-lite"),
    ("deepseek", "DeepSeek", "deepseek-chat"),
    ("openai", "OpenAI GPT", "gpt-4o-mini"),
    ("anthropic", "Anthropic Claude", "claude-3-5-sonnet-latest"),
    ("meta", "Meta AI (Llama)", "Llama-3.3-70B-Instruct"),
]


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    # Safely migrate existing SQLite/Postgres DBs if meta_decision column was added
    try:
        from sqlalchemy import text
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE ai_consensus ADD COLUMN meta_decision VARCHAR(20) NOT NULL DEFAULT 'NO_TRADE'"))
    except Exception:
        pass
    try:
        from sqlalchemy import text
        with engine.begin() as conn:
            conn.execute(text("UPDATE ai_model_configs SET model_name = 'gemini-3.5-flash-lite' WHERE model_name = 'gemini-2.5-flash'"))
    except Exception:
        pass
    try:
        from sqlalchemy import text
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE user_settings ADD COLUMN auto_scan_all_market BOOLEAN NOT NULL DEFAULT 1"))
    except Exception:
        pass
    try:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE user_settings ADD COLUMN selected_wallet VARCHAR(20) NOT NULL DEFAULT 'DEMO'"))
    except Exception:
        pass
    for col_ddl in (
        "ALTER TABLE users ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'TRADER'",
        "ALTER TABLE users ADD COLUMN is_suspended BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN real_trading_allowed BOOLEAN NOT NULL DEFAULT 1",
        "ALTER TABLE users ADD COLUMN last_login_at DATETIME",
        "ALTER TABLE users ADD COLUMN reset_token_hash VARCHAR(128)",
        "ALTER TABLE users ADD COLUMN reset_token_expires DATETIME",
        "ALTER TABLE user_settings ADD COLUMN custom_ai_instructions TEXT",
        "ALTER TABLE user_settings ADD COLUMN strategy_enabled BOOLEAN NOT NULL DEFAULT TRUE",
        "ALTER TABLE user_settings ADD COLUMN active_market VARCHAR(20) NOT NULL DEFAULT 'CRYPTO'",
        "ALTER TABLE user_settings ADD COLUMN market_selected BOOLEAN NOT NULL DEFAULT FALSE",
        "ALTER TABLE user_settings ADD COLUMN enabled_markets JSON",
        "ALTER TABLE user_settings ADD COLUMN market_preferences JSON",
        "ALTER TABLE positions ADD COLUMN market_type VARCHAR(20) NOT NULL DEFAULT 'CRYPTO'",
        "ALTER TABLE orders ADD COLUMN market_type VARCHAR(20) NOT NULL DEFAULT 'CRYPTO'",
        "ALTER TABLE trades ADD COLUMN market_type VARCHAR(20) NOT NULL DEFAULT 'CRYPTO'",
        "ALTER TABLE ai_consensus ADD COLUMN market_type VARCHAR(20) NOT NULL DEFAULT 'CRYPTO'",
        "ALTER TABLE ai_analyses ADD COLUMN market_type VARCHAR(20) NOT NULL DEFAULT 'CRYPTO'",
        "ALTER TABLE backtest_results ADD COLUMN market_type VARCHAR(20) NOT NULL DEFAULT 'CRYPTO'",
    ):
        try:
            with engine.begin() as conn:
                conn.execute(text(col_ddl))
        except Exception:
            pass


def ensure_saas_defaults(db: Session) -> None:
    default_plans = [
        ("FREE_DEMO", "Free Demo Plan", 0.0, 0.0, 5, 10000.0, 100, True, False),
        ("BASIC", "Basic Spot Plan", 999.0, 9990.0, 15, 50000.0, 500, True, True),
        ("PRO", "Pro Quant Plan", 2499.0, 24990.0, 50, 500000.0, 2500, True, True),
        ("CUSTOM", "Enterprise Custom", 9999.0, 99990.0, 200, 5000000.0, 10000, True, True),
    ]
    for code, name, m_px, y_px, max_t, max_cap, max_ai, demo_ok, real_ok in default_plans:
        if not db.query(SubscriptionPlan).filter(SubscriptionPlan.code == code).first():
            db.add(
                SubscriptionPlan(
                    code=code,
                    name=name,
                    monthly_price_inr=m_px,
                    yearly_price_inr=y_px,
                    max_daily_trades=max_t,
                    max_capital_inr=max_cap,
                    max_ai_analyses_per_day=max_ai,
                    demo_access=demo_ok,
                    real_trading_eligible=real_ok,
                )
            )
    if not db.query(GlobalTradingSettings).first():
        db.add(GlobalTradingSettings())
    for key, display_name, default_model in DEFAULT_AI_PROVIDERS:
        if not db.query(GlobalAIProvider).filter(GlobalAIProvider.provider_key == key).first():
            db.add(GlobalAIProvider(provider_key=key, display_name=display_name, model_name=default_model))
    db.flush()


def ensure_default_strategy(db: Session) -> StrategyVersion:
    strategy = db.query(Strategy).filter(Strategy.name == "EMA_RSI_MACD_CONFLUENCE").first()
    if not strategy:
        strategy = Strategy(
            name="EMA_RSI_MACD_CONFLUENCE",
            description="Multi-timeframe EMA(9/21/50), RSI(14), MACD(12/26/9), ATR(14), Volume MA(20) Spot Strategy",
            is_active=True,
        )
        db.add(strategy)
        db.flush()

    version = (
        db.query(StrategyVersion)
        .filter(StrategyVersion.strategy_id == strategy.id, StrategyVersion.is_active.is_(True))
        .first()
    )
    if not version:
        version = StrategyVersion(
            strategy_id=strategy.id,
            version="1.0.0",
            is_active=True,
            config_json={
                "primary_timeframe": "1m",
                "confirm_timeframes": ["5m", "15m"],
                "ema_fast": 9,
                "ema_mid": 21,
                "ema_slow": 50,
                "rsi_period": 14,
                "rsi_bull_min": 45.0,
                "rsi_bull_max": 72.0,
                "rsi_bear_max": 55.0,
                "rsi_bear_min": 28.0,
                "macd_fast": 12,
                "macd_slow": 26,
                "macd_signal": 9,
                "atr_period": 14,
                "volume_ma_period": 20,
                "min_volume_ratio": 1.0,
                "min_net_rr": 1.5,
                "max_atr_pct": 3.5,
                "min_atr_pct": 0.03,
            },
        )
        db.add(version)
        db.flush()
    return version


def provision_user_defaults(db: Session, user: User) -> None:
    settings = get_settings()
    ensure_default_strategy(db)
    ensure_saas_defaults(db)

    if not db.query(UserSubscription).filter(UserSubscription.user_id == user.id).first():
        free_plan = db.query(SubscriptionPlan).filter(SubscriptionPlan.code == "FREE_DEMO").first()
        if free_plan:
            db.add(UserSubscription(user_id=user.id, plan_id=free_plan.id, status="ACTIVE"))

    if not db.query(UserSettings).filter(UserSettings.user_id == user.id).first():
        db.add(
            UserSettings(
                user_id=user.id,
                project_name=settings.APP_NAME,
                trading_mode="PAPER",
                live_trading_enabled=False,
                live_checks_completed=False,
                bot_status="PAUSED",
                supported_pairs=settings.default_symbols_list,
                primary_timeframe=settings.DEFAULT_TIMEFRAME,
                usdt_inr_rate=85.0,
            )
        )

    if not db.query(RiskConfiguration).filter(RiskConfiguration.user_id == user.id).first():
        starting_inr = settings.DEFAULT_STARTING_CAPITAL_INR
        util_pct = settings.DEFAULT_MAX_CAPITAL_UTILISATION_PCT
        db.add(
            RiskConfiguration(
                user_id=user.id,
                starting_capital_inr=starting_inr,
                trading_capital_inr=starting_inr,
                max_capital_utilisation_pct=util_pct,
                max_deploy_amount_inr=round(starting_inr * util_pct / 100.0, 2),
                min_reserve_balance_inr=round(starting_inr * (100.0 - util_pct) / 100.0, 2),
                max_loss_per_trade_pct=settings.DEFAULT_MAX_RISK_PER_TRADE_PCT,
                max_daily_loss_pct=settings.DEFAULT_MAX_DAILY_LOSS_PCT,
                max_weekly_loss_pct=settings.DEFAULT_MAX_WEEKLY_LOSS_PCT,
                max_monthly_loss_pct=settings.DEFAULT_MAX_MONTHLY_LOSS_PCT,
                max_trades_per_day=settings.DEFAULT_MAX_TRADES_PER_DAY,
                max_open_positions=settings.DEFAULT_MAX_CONCURRENT_POSITIONS,
                min_reward_to_risk=settings.DEFAULT_MIN_REWARD_TO_RISK,
                min_confidence_threshold=settings.DEFAULT_MIN_AI_CONFIDENCE,
            )
        )

    if not db.query(PaperTradingRecord).filter(PaperTradingRecord.user_id == user.id).first():
        initial_usdt = round(settings.DEFAULT_STARTING_CAPITAL_INR / 85.0, 4)
        db.add(
            PaperTradingRecord(
                user_id=user.id,
                usdt_balance=initial_usdt,
                initial_usdt_balance=initial_usdt,
            )
        )

    for key, display_name, default_model in DEFAULT_AI_PROVIDERS:
        existing = (
            db.query(AIProvider)
            .filter(AIProvider.user_id == user.id, AIProvider.provider_key == key)
            .first()
        )
        if not existing:
            provider = AIProvider(
                user_id=user.id,
                provider_key=key,
                display_name=display_name,
                enabled=True,
                status="UNCONFIGURED",
            )
            db.add(provider)
            db.flush()
            db.add(
                AIModelConfig(
                    provider_id=provider.id,
                    model_name=default_model,
                    timeout_seconds=15,
                    max_retries=1,
                    temperature=0.1,
                    is_active=True,
                )
            )

    if not db.query(WorkerHealth).filter(WorkerHealth.worker_name == "primary_trading_worker").first():
        db.add(WorkerHealth(worker_name="primary_trading_worker", status="STOPPED", active_mode="PAPER"))

    # Seed isolated per-market paper accounts (INDIAN in INR, FOREX in USD, CRYPTO in USDT)
    default_market_accts = [
        ("INDIAN", "INR", 100000.0),
        ("FOREX", "USD", 1000.0),
        ("CRYPTO", "USDT", round(settings.DEFAULT_STARTING_CAPITAL_INR / 85.0, 4)),
    ]
    for mkt, curr, bal in default_market_accts:
        if not db.query(MarketPaperAccount).filter(
            MarketPaperAccount.user_id == user.id, MarketPaperAccount.market_type == mkt
        ).first():
            db.add(MarketPaperAccount(user_id=user.id, market_type=mkt, currency=curr, balance=bal, initial_balance=bal))

    # Seed global market configs if missing
    default_global_markets = [
        ("INDIAN", "Indian Stock Market (NSE / BSE)", "yahoo_nse", ["NIFTY 50", "BANK NIFTY", "SENSEX", "FINNIFTY"], {"trend": 30, "momentum": 25, "oi_pcr": 25, "volatility": 20}),
        ("FOREX", "Forex Currency Market", "yahoo_fx", ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"], {"trend": 35, "momentum": 25, "session": 20, "volatility": 20}),
        ("CRYPTO", "Cryptocurrency Market (Binance Spot)", "binance_spot", ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"], {"trend": 30, "momentum": 25, "volume": 25, "volatility": 20}),
    ]
    for mkt, dname, prov, insts, weights in default_global_markets:
        if not db.query(GlobalMarketConfig).filter(GlobalMarketConfig.market_type == mkt).first():
            db.add(GlobalMarketConfig(market_type=mkt, display_name=dname, enabled=True, provider_name=prov, supported_instruments=insts, scoring_weights=weights))

    db.commit()
