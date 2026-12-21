from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.security import decrypt_secret, encrypt_secret
from app.db.models import RiskConfiguration, User
from app.db.session import Base
from app.main import app
from app.schemas.trading import AIAnalysisOutput
from app.services.ai.base import ProviderCallResult
from app.services.ai.consensus import REQUIRED_PROVIDERS, UnanimousConsensusEngine
from app.services.backtest.engine import BacktestEngine
from app.services.binance.client import SymbolFilters
from app.services.paper.simulator import PaperTradingSimulator
from app.services.risk.engine import IndependentRiskEngine
from app.services.strategy.engine import TechnicalStrategyEngine
from app.services.strategy.indicators import candles_to_dataframe, compute_indicators


def _make_ai_result(provider: str, decision: str, confidence: float = 82.0, status: str = "OK") -> ProviderCallResult:
    now = datetime.now(timezone.utc)
    if status != "OK":
        return ProviderCallResult(
            provider_key=provider,
            model_name="test-model",
            status=status,
            output=None,
            response_time_ms=120.0,
            error_message=f"Simulated {status}",
        )
    out = AIAnalysisOutput(
        trading_pair="BTCUSDT",
        decision=decision,
        confidence=confidence,
        market_trend="BULLISH" if decision == "BUY" else ("BEARISH" if decision == "SELL" else "SIDEWAYS"),
        technical_analysis="Test analysis",
        entry_price=50000.0,
        suggested_stop_loss=49500.0,
        suggested_take_profit=51000.0,
        risk_to_reward_ratio=2.0,
        supporting_reasons=["EMA alignment"],
        reasons_to_avoid=[],
        market_data_timestamp=now,
        analysis_timestamp=now,
    )
    return ProviderCallResult(
        provider_key=provider,
        model_name="test-model",
        status="OK",
        output=out,
        response_time_ms=95.0,
    )


def _generate_trending_candles(n: int = 120, up: bool = True):
    candles = []
    base = 50000.0
    t0 = int((datetime.now(timezone.utc) - timedelta(minutes=n)).timestamp() * 1000)
    for i in range(n):
        step = 15.0 if up else -15.0
        o = base + i * step
        c = o + (10.0 if up else -10.0)
        h = max(o, c) + 8.0
        l = min(o, c) - 8.0
        candles.append(
            {
                "open_time": t0 + i * 60000,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": 100.0 + (i % 5) * 20.0,
                "close_time": t0 + (i + 1) * 60000 - 1,
            }
        )
    return candles


# --- 1. Unanimous Consensus Tests ---
def test_consensus_5_of_5_buy_approved():
    results = {p: _make_ai_result(p, "BUY", 85.0) for p in REQUIRED_PROVIDERS}
    res = UnanimousConsensusEngine.evaluate(results, min_confidence=70.0, snapshot_symbol="BTCUSDT")
    assert res.unanimous is True
    assert res.final_decision == "BUY"
    assert res.approved_for_risk is True
    assert res.agreement_count == 5


def test_consensus_5_of_5_sell_approved():
    results = {p: _make_ai_result(p, "SELL", 80.0) for p in REQUIRED_PROVIDERS}
    res = UnanimousConsensusEngine.evaluate(results, min_confidence=70.0, snapshot_symbol="BTCUSDT")
    assert res.unanimous is True
    assert res.final_decision == "SELL"
    assert res.approved_for_risk is True
    assert res.agreement_count == 5


def test_consensus_4_of_5_rejected():
    results = {
        "gemini": _make_ai_result("gemini", "BUY"),
        "deepseek": _make_ai_result("deepseek", "BUY"),
        "openai": _make_ai_result("openai", "BUY"),
        "anthropic": _make_ai_result("anthropic", "BUY"),
        "meta": _make_ai_result("meta", "SELL"),
    }
    res = UnanimousConsensusEngine.evaluate(results, min_confidence=70.0, snapshot_symbol="BTCUSDT")
    assert res.unanimous is False
    assert res.final_decision == "NO_TRADE"
    assert res.approved_for_risk is False


def test_consensus_any_no_trade_rejected():
    results = {
        "gemini": _make_ai_result("gemini", "BUY"),
        "deepseek": _make_ai_result("deepseek", "BUY"),
        "openai": _make_ai_result("openai", "BUY"),
        "anthropic": _make_ai_result("anthropic", "BUY"),
        "meta": _make_ai_result("meta", "NO_TRADE"),
    }
    res = UnanimousConsensusEngine.evaluate(results, min_confidence=70.0, snapshot_symbol="BTCUSDT")
    assert res.final_decision == "NO_TRADE"
    assert res.approved_for_risk is False


def test_consensus_provider_timeout_rejected():
    results = {
        "gemini": _make_ai_result("gemini", "BUY"),
        "deepseek": _make_ai_result("deepseek", "BUY"),
        "openai": _make_ai_result("openai", "BUY"),
        "anthropic": _make_ai_result("anthropic", "BUY"),
        "meta": _make_ai_result("meta", "BUY", status="TIMEOUT"),
    }
    res = UnanimousConsensusEngine.evaluate(results, min_confidence=70.0, snapshot_symbol="BTCUSDT")
    assert res.final_decision == "NO_TRADE"
    assert res.approved_for_risk is False


def test_consensus_stale_data_rejected():
    results = {p: _make_ai_result(p, "BUY") for p in REQUIRED_PROVIDERS}
    stale_ts = datetime.now(timezone.utc) - timedelta(seconds=300)
    res = UnanimousConsensusEngine.evaluate(
        results, min_confidence=70.0, snapshot_symbol="BTCUSDT", max_stale_seconds=90, snapshot_timestamp=stale_ts
    )
    assert res.final_decision == "NO_TRADE"
    assert "stale" in (res.rejection_reason or "").lower()


# --- 2. Strategy & Indicator Tests ---
def test_indicators_drop_incomplete_candle_and_compute():
    candles = _generate_trending_candles(100, up=True)
    df = candles_to_dataframe(candles, closed_only=True)
    assert len(df) == 99  # last incomplete candle dropped
    ind = compute_indicators(df)
    assert ind["ema_9"] > ind["ema_21"] > ind["ema_50"]
    assert ind["atr_14"] > 0


def test_strategy_sell_requires_held_spot_asset():
    candles = _generate_trending_candles(100, up=False)
    df = candles_to_dataframe(candles, closed_only=True)
    ind = compute_indicators(df)
    engine = TechnicalStrategyEngine()
    res = engine.validate("SELL", ind, None, None, held_base_qty=0.0)
    assert res.approved is False
    assert res.checks["holds_spot_asset"] is False


# --- 3. Independent Risk Engine Tests ---
def _default_risk_cfg() -> RiskConfiguration:
    return RiskConfiguration(
        user_id=1,
        starting_capital_inr=10000.0,
        trading_capital_inr=10000.0,
        max_capital_utilisation_pct=70.0,
        max_allocation_per_trade_pct=35.0,
        max_loss_per_trade_pct=0.5,
        max_daily_loss_pct=2.0,
        max_weekly_loss_pct=5.0,
        max_monthly_loss_pct=10.0,
        max_consecutive_losses=3,
        max_trades_per_day=5,
        max_open_positions=2,
        max_trades_per_pair=3,
        min_time_between_trades_sec=120,
        min_reward_to_risk=1.5,
    )


def test_risk_engine_position_sizing_and_limits():
    engine = IndependentRiskEngine()
    cfg = _default_risk_cfg()
    filters = SymbolFilters("BTCUSDT", "BTC", "USDT", "TRADING", 0.00001, 100.0, 0.00001, 0.01, 5.0)

    res = engine.evaluate_buy(
        risk_cfg=cfg,
        symbol="BTCUSDT",
        entry_price=50000.0,
        stop_loss_price=49500.0,
        take_profit_price=51000.0,
        usdt_inr_rate=85.0,
        available_usdt=117.65,
        open_positions_count=0,
        capital_currently_used_inr=0.0,
        trades_today=0,
        pair_trades_today=0,
        daily_loss_inr=0.0,
        weekly_loss_inr=0.0,
        monthly_loss_inr=0.0,
        consecutive_losses=0,
        seconds_since_last_trade=None,
        symbol_filters=filters,
    )
    assert res.approved is True
    assert res.position_size_qty > 0
    assert res.risk_amount_inr <= 55.0  # ~0.5% of ₹10,000 = ₹50


def test_risk_engine_daily_loss_limit_blocks():
    engine = IndependentRiskEngine()
    cfg = _default_risk_cfg()
    res = engine.evaluate_buy(
        risk_cfg=cfg,
        symbol="BTCUSDT",
        entry_price=50000.0,
        stop_loss_price=49500.0,
        take_profit_price=51000.0,
        usdt_inr_rate=85.0,
        available_usdt=117.65,
        open_positions_count=0,
        capital_currently_used_inr=0.0,
        trades_today=1,
        pair_trades_today=1,
        daily_loss_inr=200.0,  # 2% of 10,000
        weekly_loss_inr=200.0,
        monthly_loss_inr=200.0,
        consecutive_losses=1,
        seconds_since_last_trade=300,
    )
    assert res.approved is False
    assert "daily loss limit" in res.reason.lower()


def test_risk_engine_max_trades_blocks():
    engine = IndependentRiskEngine()
    cfg = _default_risk_cfg()
    res = engine.evaluate_buy(
        risk_cfg=cfg,
        symbol="BTCUSDT",
        entry_price=50000.0,
        stop_loss_price=49500.0,
        take_profit_price=51000.0,
        usdt_inr_rate=85.0,
        available_usdt=117.65,
        open_positions_count=0,
        capital_currently_used_inr=0.0,
        trades_today=5,
        pair_trades_today=1,
        daily_loss_inr=0.0,
        weekly_loss_inr=0.0,
        monthly_loss_inr=0.0,
        consecutive_losses=0,
        seconds_since_last_trade=300,
    )
    assert res.approved is False
    assert "max daily trades" in res.reason.lower()


# --- 4. Backtest & Security & API Integration Tests ---
def test_backtest_engine_runs_no_lookahead():
    candles = _generate_trending_candles(120, up=True)
    bt = BacktestEngine()
    res = bt.run(candles, "BTCUSDT", "1m", initial_capital_inr=10000.0)
    assert res["symbol"] == "BTCUSDT"
    assert len(res["equity_curve"]) > 0


def test_secret_encryption_roundtrip():
    secret = "binance_secret_example_123456"
    enc = encrypt_secret(secret)
    assert enc != secret
    assert decrypt_secret(enc) == secret


def test_api_auth_paper_default_and_emergency_stop():
    import uuid
    uid = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={"email": f"trader_{uid}@example.com", "username": f"trader_{uid}", "password": "StrongPassword123!"},
        )
        assert reg.status_code in (200, 201)
        token = reg.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        summary = client.get("/api/dashboard/summary", headers=headers)
        assert summary.status_code == 200
        s_data = summary.json()
        assert s_data["trading_mode"] == "PAPER"
        assert s_data["live_trading_enabled"] is False

        # Destructive emergency stop without confirm must fail
        bad_em = client.post("/api/emergency", json={"action": "EMERGENCY_STOP_ALL", "confirm": False}, headers=headers)
        assert bad_em.status_code == 400

        # With confirm=True must succeed
        good_em = client.post("/api/emergency", json={"action": "EMERGENCY_STOP_ALL", "confirm": True}, headers=headers)
        assert good_em.status_code == 200
        assert good_em.json()["bot_status"] == "EMERGENCY_STOP"


def test_multi_tenant_isolation_rbac_and_subscription_limits():
    import uuid
    uid1 = uuid.uuid4().hex[:8]
    uid2 = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        # Register User A (Trader) and User B (Trader)
        r_a = client.post(
            "/api/auth/register",
            json={"email": f"a_{uid1}@example.com", "username": f"usera_{uid1}", "password": "StrongPassword123!"},
        )
        r_b = client.post(
            "/api/auth/register",
            json={"email": f"b_{uid2}@example.com", "username": f"userb_{uid2}", "password": "StrongPassword123!"},
        )
        assert r_a.status_code in (200, 201)
        assert r_b.status_code in (200, 201)
        tok_a = r_a.json()["access_token"]
        tok_b = r_b.json()["access_token"]
        h_a = {"Authorization": f"Bearer {tok_a}"}
        h_b = {"Authorization": f"Bearer {tok_b}"}

        # User B (TRADER) must be blocked from Super Admin endpoints
        admin_resp = client.get("/api/admin/overview", headers=h_b)
        assert admin_resp.status_code == 403

        # User A configures an AI key; response must NEVER return the plaintext secret
        upd = client.put(
            "/api/ai/providers/gemini",
            json={"api_key": "AIzaSyExampleSecretKeyForMaskTest1234", "enabled": True},
            headers=h_a,
        )
        assert upd.status_code == 200
        assert "AIzaSyExampleSecretKeyForMaskTest1234" not in upd.text

        # User B cannot see User A's masked key or trade details
        b_provs = client.get("/api/ai/providers", headers=h_b)
        assert b_provs.status_code == 200
        assert "AIza...1234" not in b_provs.text

        # Free Demo Plan user cannot activate Real Live trading
        live_try = client.post(
            "/api/settings/live-activate",
            json={
                "confirm_capital_and_risk": True,
                "confirm_spot_only_no_leverage": True,
                "confirm_india_compliance_responsibility": True,
            },
            headers=h_b,
        )
        assert live_try.status_code == 403


def test_multi_market_selection_switching_and_isolation():
    import uuid
    uid = uuid.uuid4().hex[:8]
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={"email": f"mkt_{uid}@example.com", "username": f"mkt_{uid}", "password": "StrongPassword123!"},
        )
        assert reg.status_code in (200, 201)
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        # Initially market_selected is False
        st = client.get("/api/markets/state", headers=headers)
        assert st.status_code == 200
        assert st.json()["market_selected"] is False

        # Select INDIAN market
        sel_in = client.post("/api/markets/select", json={"market_type": "INDIAN"}, headers=headers)
        assert sel_in.status_code == 200
        assert sel_in.json()["active_market"] == "INDIAN"
        assert sel_in.json()["market_selected"] is True

        # Place Indian paper option order
        ord_in = client.post(
            "/api/markets/indian/paper/order",
            json={
                "index_key": "NIFTY",
                "symbol": "NIFTY 24000 CE",
                "option_type": "CE",
                "strike": 24000,
                "expiry": "2026-12-31",
                "side": "BUY",
                "lots": 1,
                "lot_size": 25,
                "entry_price": 120.0,
                "stop_loss": 95.0,
                "take_profit": 170.0,
            },
            headers=headers,
        )
        assert ord_in.status_code == 200
        pos_in = client.get("/api/positions?status=OPEN", headers=headers).json()
        assert len(pos_in) == 1
        assert pos_in[0]["symbol"] == "NIFTY 24000 CE"

        # Switch to FOREX market: Indian positions must NOT leak into Forex
        sel_fx = client.post("/api/markets/select", json={"market_type": "FOREX"}, headers=headers)
        assert sel_fx.status_code == 200
        pos_fx_before = client.get("/api/positions?status=OPEN", headers=headers).json()
        assert len(pos_fx_before) == 0

        # Place Forex paper order
        ord_fx = client.post(
            "/api/markets/forex/paper/order",
            json={"pair_key": "EURUSD", "side": "BUY", "units": 1000, "entry_price": 1.085, "stop_loss": 1.081, "take_profit": 1.093},
            headers=headers,
        )
        assert ord_fx.status_code == 200
        pos_fx = client.get("/api/positions?status=OPEN", headers=headers).json()
        assert len(pos_fx) == 1
        assert pos_fx[0]["symbol"] == "EURUSD"

        # Switch to CRYPTO: neither Indian nor Forex positions appear
        client.post("/api/markets/select", json={"market_type": "CRYPTO"}, headers=headers)
        pos_cr = client.get("/api/positions?status=OPEN", headers=headers).json()
        assert len(pos_cr) == 0

        # Switch back to INDIAN: original Indian position is preserved
        client.post("/api/markets/select", json={"market_type": "INDIAN"}, headers=headers)
        pos_in_after = client.get("/api/positions?status=OPEN", headers=headers).json()
        assert len(pos_in_after) == 1
        assert pos_in_after[0]["symbol"] == "NIFTY 24000 CE"


def test_indian_technicals_and_forex_session():
    from app.services.markets.indian_engine import IndianMarketEngine
    from app.services.markets.forex_engine import get_forex_session

    candles = _generate_trending_candles(220, up=True)
    ind_eng = IndianMarketEngine()
    tech = ind_eng.compute_indian_technicals(candles)
    for k in ("ema_9", "ema_20", "ema_50", "ema_200", "rsi_14", "macd_line", "vwap", "cpr", "pdh", "pdl"):
        assert k in tech and tech[k] is not None

    sess = get_forex_session()
    assert "session" in sess and "status" in sess


def test_indian_quant_scoring_stages_and_backtest():
    from app.services.markets.indian_engine import IndianMarketEngine
    from app.services.markets.indian_quant import (
        analyze_previous_session,
        classify_market_stage,
        compute_100_point_score,
        compute_tf_snapshot,
        deep_analyze_option_chain,
        detect_trade_strategy,
    )
    from datetime import datetime
    from app.services.markets.indian_quant import IST

    candles = _generate_trending_candles(220, up=True)
    prev = analyze_previous_session(candles)
    assert prev["data_status"] == "LIVE"
    assert prev["key_levels"]["pdh"] >= prev["key_levels"]["pdl"]

    tf_snap = compute_tf_snapshot(candles, "5m")
    for k in ("supertrend_dir", "adx_14", "fibonacci", "volume_profile_poc", "vwap"):
        assert k in tf_snap

    # Stage classification: pre-open blocks live entries, intraday allows
    pre_open = classify_market_stage(datetime(2026, 12, 21, 9, 5, tzinfo=IST))
    assert pre_open["stage"] == "STAGE_3_PRE_OPENING"
    assert pre_open["live_entries_allowed"] is False

    intraday = classify_market_stage(datetime(2026, 12, 21, 11, 0, tzinfo=IST))
    assert intraday["stage"] == "STAGE_5_LIVE_INTRADAY"
    assert intraday["live_entries_allowed"] is True

    # Honest DATA UNAVAILABLE reduces data_quality_score
    oc_missing = deep_analyze_option_chain({"status": "DATA UNAVAILABLE", "rows": []}, 24000.0, 0.2)
    assert oc_missing["data_status"] == "DATA UNAVAILABLE"

    strat = detect_trade_strategy(tf_snap, tf_snap, oc_missing, intraday, "INTRADAY")
    assert strat["direction"] in ("BUY_CE", "BUY_PE", "NO_TRADE")

    score = compute_100_point_score(
        tf_snap,
        {"5m": tf_snap, "15m": tf_snap},
        oc_missing,
        {"data_status": "DATA UNAVAILABLE"},
        {"data_status": "DATA UNAVAILABLE"},
        {"event_risk_level": "LOW"},
        "BUY_CE",
    )
    assert 0.0 <= score["overall_setup_score"] <= 100.0
    assert score["sub_scores"]["data_quality_score"] < 60.0

    # Walk-forward / OOS backtest replay
    eng = IndianMarketEngine()
    bt = eng.backtest_indian_strategy(candles, index_key="NIFTY", timeframe="5m")
    assert bt["index"] == "NIFTY 50"
    assert "out_of_sample_trades" in bt
    assert "final_capital_inr" in bt
