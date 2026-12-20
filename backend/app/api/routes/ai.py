import hashlib
import json
from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, record_audit_log
from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.db.init_db import provision_user_defaults
from app.db.models import (
    AIAnalysis,
    AIConsensus,
    AIModelConfig,
    AIProvider,
    DailyRiskStatistic,
    MarketDataReference,
    Order,
    PaperTradingRecord,
    Position,
    RiskConfiguration,
    StrategyVersion,
    Trade,
    TradingSignal,
    User,
    UserSettings,
)
from app.db.session import get_db
from app.schemas.trading import AIProviderResponse, AIProviderUpdate, QuickRecommendRequest
from app.services.ai.consensus import REQUIRED_PROVIDERS, UnanimousConsensusEngine
from app.services.ai.shared import resolve_effective_ai_providers
from app.services.binance.client import BinanceSpotClient
from app.services.market.multi_asset import MultiAssetMarketClient, get_asset_meta, get_live_usdinr_rate, is_multi_asset_symbol
from app.services.risk.engine import IndependentRiskEngine
from app.services.strategy.engine import TechnicalStrategyEngine
from app.services.strategy.indicators import candles_to_dataframe, compute_indicators
from app.worker.engine import TradingWorkerEngine

router = APIRouter(prefix="/api/ai", tags=["AI Providers & Consensus"])


def _serialize_provider(db: Session, p: AIProvider) -> AIProviderResponse:
    cfg = db.query(AIModelConfig).filter(AIModelConfig.provider_id == p.id, AIModelConfig.is_active.is_(True)).first()
    return AIProviderResponse(
        id=p.id,
        provider_key=p.provider_key,
        display_name=p.display_name,
        enabled=p.enabled,
        has_api_key=bool(p.encrypted_api_key),
        key_mask=p.key_mask or "",
        status=p.status,
        model_name=cfg.model_name if cfg else "",
        timeout_seconds=cfg.timeout_seconds if cfg else 15,
        max_retries=cfg.max_retries if cfg else 1,
        temperature=cfg.temperature if cfg else 0.1,
        last_latency_ms=p.last_latency_ms,
        total_calls=p.total_calls,
        total_errors=p.total_errors,
        last_error=p.last_error,
        last_checked_at=p.last_checked_at,
    )


@router.get("/providers", response_model=List[AIProviderResponse])
def list_providers(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    effective = resolve_effective_ai_providers(db, current_user)
    return [
        AIProviderResponse(
            id=p.id,
            provider_key=p.provider_key,
            display_name=p.display_name,
            enabled=p.enabled,
            has_api_key=bool(p.encrypted_api_key),
            key_mask=p.key_mask,
            status=p.status,
            model_name=p.model_name,
            timeout_seconds=p.timeout_seconds,
            max_retries=p.max_retries,
            temperature=p.temperature,
            last_latency_ms=p.last_latency_ms,
            total_calls=p.total_calls,
            total_errors=p.total_errors,
            last_error=p.last_error,
            last_checked_at=p.last_checked_at,
        )
        for p in effective
    ]


@router.put("/providers/{provider_key}", response_model=AIProviderResponse)
def update_provider(
    provider_key: str,
    payload: AIProviderUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    p = (
        db.query(AIProvider)
        .filter(AIProvider.user_id == current_user.id, AIProvider.provider_key == provider_key)
        .first()
    )
    if not p:
        raise HTTPException(status_code=404, detail="AI provider not found.")

    if payload.enabled is not None:
        p.enabled = payload.enabled
    if payload.api_key is not None and payload.api_key.strip():
        p.encrypted_api_key = encrypt_secret(payload.api_key.strip())
        p.key_mask = mask_secret(payload.api_key.strip())
        p.status = "CONFIGURED"

    cfg = db.query(AIModelConfig).filter(AIModelConfig.provider_id == p.id, AIModelConfig.is_active.is_(True)).first()
    if cfg:
        if payload.model_name is not None:
            cfg.model_name = payload.model_name
        if payload.timeout_seconds is not None:
            cfg.timeout_seconds = payload.timeout_seconds
        if payload.max_retries is not None:
            cfg.max_retries = payload.max_retries
        if payload.temperature is not None:
            cfg.temperature = payload.temperature

    db.commit()
    record_audit_log(db, current_user.id, "UPDATE_AI_PROVIDER", "ai_provider", provider_key, request=request)
    return _serialize_provider(db, p)


@router.post("/providers/{provider_key}/test")
async def test_provider(
    provider_key: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    effective = resolve_effective_ai_providers(db, current_user)
    eff_p = next((x for x in effective if x.provider_key == provider_key), None)
    if not eff_p:
        raise HTTPException(status_code=404, detail="AI provider not found.")
    if not eff_p.encrypted_api_key:
        raise HTTPException(status_code=400, detail="API key is not configured for this provider.")

    p = eff_p.db_provider
    provider_inst = UnanimousConsensusEngine.build_provider(
        provider_key=eff_p.provider_key,
        api_key=decrypt_secret(eff_p.encrypted_api_key),
        model_name=eff_p.model_name or "default",
        timeout_seconds=eff_p.timeout_seconds or 15,
    )
    result = await provider_inst.test_connection()
    p.last_checked_at = datetime.now(timezone.utc)
    p.last_latency_ms = result["latency_ms"]
    p.total_calls += 1
    if result["ok"]:
        p.status = "CONNECTED"
        p.last_error = None
    else:
        p.status = "ERROR"
        p.total_errors += 1
        p.last_error = result["error"]
    db.commit()
    return result


@router.get("/consensus")
def list_consensus(limit: int = 25, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(AIConsensus)
        .filter(AIConsensus.user_id == current_user.id)
        .order_by(AIConsensus.created_at.desc())
        .limit(limit)
        .all()
    )
    out = []
    for c in rows:
        trade = db.query(Trade).filter(Trade.consensus_id == c.id).first()
        pos = db.query(Position).filter(Position.consensus_id == c.id).first()
        sig = db.query(TradingSignal).filter(TradingSignal.consensus_id == c.id).first()
        order = db.query(Order).filter(Order.consensus_id == c.id).first()
        analyses = (
            db.query(AIAnalysis)
            .filter(AIAnalysis.user_id == current_user.id, AIAnalysis.market_data_ref_id == c.market_data_ref_id)
            .all()
        )

        if trade:
            exec_status = "CLOSED"
            exec_reason = trade.execution_status
            pnl_inr = round(trade.net_pnl_inr, 2)
            notional_inr = trade.entry_price * trade.quantity * 85.0
            pnl_pct = round((trade.net_pnl_inr / notional_inr * 100.0), 2) if notional_inr > 0 else 0.0
        elif pos and pos.status == "OPEN":
            exec_status = "OPEN"
            exec_reason = "Active open position"
            pnl_inr = round(pos.unrealised_pnl_inr, 2)
            notional_inr = pos.entry_price * pos.quantity * 85.0
            pnl_pct = round((pos.unrealised_pnl_inr / notional_inr * 100.0), 2) if notional_inr > 0 else 0.0
        elif order:
            exec_status = f"ORDER_{order.status}"
            exec_reason = order.error_message or f"Order {order.status}"
            pnl_inr = None
            pnl_pct = None
        elif sig and not sig.strategy_approved:
            exec_status = "STRATEGY_REJECTED"
            exec_reason = sig.rejection_reason or "Rejected by Strategy Engine"
            pnl_inr = None
            pnl_pct = None
        elif sig and not sig.risk_approved:
            exec_status = "RISK_REJECTED"
            exec_reason = sig.rejection_reason or "Rejected by Risk Engine"
            pnl_inr = None
            pnl_pct = None
        elif c.unanimous and c.approved_for_risk:
            exec_status = "APPROVED_NO_ORDER"
            exec_reason = c.rejection_reason or "Approved by AI, awaiting/skipped execution (check engine mode or balance)"
            pnl_inr = None
            pnl_pct = None
        else:
            exec_status = "REJECTED"
            exec_reason = c.rejection_reason or "No unanimous AI consensus"
            pnl_inr = None
            pnl_pct = None

        out.append(
            {
                "id": c.id,
                "symbol": c.symbol,
                "timeframe": c.timeframe,
                "final_decision": c.final_decision,
                "unanimous": c.unanimous,
                "agreement_count": c.agreement_count,
                "approved_for_risk": c.approved_for_risk,
                "rejection_reason": exec_reason if c.approved_for_risk else c.rejection_reason,
                "gemini_decision": c.gemini_decision,
                "deepseek_decision": c.deepseek_decision,
                "openai_decision": c.openai_decision,
                "anthropic_decision": c.anthropic_decision,
                "meta_decision": c.meta_decision,
                "created_at": c.created_at,
                "execution_status": exec_status,
                "execution_reason": exec_reason,
                "trade_id": trade.id if trade else None,
                "position_id": pos.id if pos else None,
                "mode": trade.mode if trade else (pos.mode if pos else (order.mode if order else None)),
                "entry_price": trade.entry_price if trade else (pos.entry_price if pos else None),
                "exit_price": trade.exit_price if trade else None,
                "quantity": trade.quantity if trade else (pos.quantity if pos else None),
                "stop_loss": trade.stop_loss if trade else (pos.stop_loss if pos else None),
                "take_profit": trade.take_profit if trade else (pos.take_profit if pos else None),
                "fees_inr": trade.fees_inr if trade else None,
                "pnl_inr": pnl_inr,
                "pnl_pct": pnl_pct,
                "ai_analyses": [
                    {
                        "provider_key": a.provider_key,
                        "model_name": a.model_name,
                        "decision": a.decision,
                        "confidence": a.confidence,
                        "entry_price": a.entry_price,
                        "suggested_stop_loss": a.suggested_stop_loss,
                        "suggested_take_profit": a.suggested_take_profit,
                        "technical_analysis": a.technical_analysis,
                        "response_time_ms": a.response_time_ms,
                    }
                    for a in analyses
                ],
            }
        )
    return out


@router.get("/analyses")
def list_analyses(limit: int = 40, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(AIAnalysis)
        .filter(AIAnalysis.user_id == current_user.id)
        .order_by(AIAnalysis.analysis_timestamp.desc())
        .limit(limit)
        .all()
    )
    return rows


@router.get("/performance")
def ai_performance(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    providers = db.query(AIProvider).filter(AIProvider.user_id == current_user.id).all()
    analyses = db.query(AIAnalysis).filter(AIAnalysis.user_id == current_user.id).all()
    trades = db.query(Trade).filter(Trade.user_id == current_user.id).all()

    stats = []
    for p_key in REQUIRED_PROVIDERS:
        p_obj = next((x for x in providers if x.provider_key == p_key), None)
        p_analyses = [a for a in analyses if a.provider_key == p_key]
        buys = sum(1 for a in p_analyses if a.decision == "BUY")
        sells = sum(1 for a in p_analyses if a.decision == "SELL")
        no_trades = sum(1 for a in p_analyses if a.decision == "NO_TRADE")
        errors = sum(1 for a in p_analyses if a.status != "OK")
        avg_latency = (
            round(sum(a.response_time_ms for a in p_analyses) / len(p_analyses), 2)
            if p_analyses
            else (p_obj.last_latency_ms or 0.0 if p_obj else 0.0)
        )
        # Realised trade outcomes where this AI participated in 4/4 consensus
        wins = sum(1 for t in trades if t.net_pnl_inr > 0)
        total_t = len(trades)
        stats.append(
            {
                "provider_key": p_key,
                "display_name": p_obj.display_name if p_obj else p_key,
                "total_analyses": len(p_analyses),
                "buy_count": buys,
                "sell_count": sells,
                "no_trade_count": no_trades,
                "error_count": errors,
                "avg_latency_ms": avg_latency,
                "realised_trades_participated": total_t,
                "realised_win_rate_pct": round((wins / total_t * 100.0), 2) if total_t else 0.0,
            }
        )
    return stats


@router.post("/run-cycle/{symbol}")
async def run_manual_cycle(
    symbol: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    worker = TradingWorkerEngine()
    return await worker.process_symbol_cycle(db, current_user, symbol.upper(), force_evaluate=True)


@router.post("/quick-recommend")
async def quick_ai_recommendation(
    payload: QuickRecommendRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Analyze any selected instrument & timeframe across all enabled AI models + Strategy + Risk Engine.
    NEVER places an order automatically.
    """
    sym = payload.symbol.strip().upper()
    tf = payload.timeframe
    app_settings = get_settings()
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    r_cfg = db.query(RiskConfiguration).filter(RiskConfiguration.user_id == current_user.id).first()
    if not u_set or not r_cfg:
        raise HTTPException(status_code=404, detail="User settings or risk config not found.")

    is_multi = is_multi_asset_symbol(sym)
    asset_meta = get_asset_meta(sym) if is_multi else None
    asset_class = asset_meta["asset_class"] if asset_meta else "CRYPTO"
    usdinr_rate = await get_live_usdinr_rate()

    try:
        if is_multi:
            ma = MultiAssetMarketClient()
            klines_tf = await ma.get_klines(sym, interval=tf, limit=120)
            klines_5m = await ma.get_klines(sym, interval="5m", limit=100)
            klines_15m = await ma.get_klines(sym, interval="15m", limit=100)
            filters = ma.get_symbol_filters(sym)
            live_price = float((await ma.get_ticker_summary(sym))["price"])
        else:
            pub = BinanceSpotClient(testnet=False)
            klines_tf = await pub.get_klines(sym, interval=tf, limit=120)
            klines_5m = await pub.get_klines(sym, interval="5m", limit=100)
            klines_15m = await pub.get_klines(sym, interval="15m", limit=100)
            filters = await pub.get_symbol_filters(sym)
            live_price = await pub.get_ticker_price(sym)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed fetching live market data for {sym}: {exc}")

    df_tf = candles_to_dataframe(klines_tf, closed_only=True)
    df_5m = candles_to_dataframe(klines_5m, closed_only=True)
    df_15m = candles_to_dataframe(klines_15m, closed_only=True)
    if len(df_tf) < 55:
        raise HTTPException(status_code=400, detail=f"Insufficient closed candles for {sym} ({tf}).")

    ind_tf = compute_indicators(df_tf)
    ind_5m = compute_indicators(df_5m)
    ind_15m = compute_indicators(df_15m)

    now_dt = datetime.now(timezone.utc)
    candle_close_dt = datetime.fromtimestamp(ind_tf["close_time"] / 1000.0, tz=timezone.utc)
    freshness_secs = round(max(0.0, (now_dt - candle_close_dt).total_seconds()), 1)

    snapshot = {
        "symbol": sym,
        "asset_class": asset_class,
        "timeframe": tf,
        "market_data_timestamp": now_dt.isoformat(),
        "closed_candle": {
            "open": ind_tf["open"],
            "high": ind_tf["high"],
            "low": ind_tf["low"],
            "close": ind_tf["close"],
            "volume": ind_tf["volume"],
        },
        "indicators_primary": ind_tf,
        "indicators_5m": {"ema_9": ind_5m["ema_9"], "ema_21": ind_5m["ema_21"], "ema_50": ind_5m["ema_50"], "rsi_14": ind_5m["rsi_14"]},
        "indicators_15m": {"ema_9": ind_15m["ema_9"], "ema_21": ind_15m["ema_21"], "ema_50": ind_15m["ema_50"], "rsi_14": ind_15m["rsi_14"]},
        "custom_instructions": (getattr(u_set, "custom_ai_instructions", None) or "").strip(),
    }

    eff_providers = resolve_effective_ai_providers(db, current_user)
    enabled_keys = tuple(p.provider_key for p in eff_providers if p.enabled and p.encrypted_api_key)
    if not enabled_keys:
        raise HTTPException(status_code=400, detail="No AI providers are enabled. Configure AI providers first.")

    providers_map = {}
    for p in eff_providers:
        if not p.enabled or not p.encrypted_api_key:
            continue
        providers_map[p.provider_key] = UnanimousConsensusEngine.build_provider(
            provider_key=p.provider_key,
            api_key=decrypt_secret(p.encrypted_api_key),
            model_name=p.model_name or "default",
            timeout_seconds=p.timeout_seconds or 15,
            max_retries=p.max_retries or 1,
            temperature=p.temperature if p.temperature is not None else 0.1,
        )

    consensus = await UnanimousConsensusEngine().run_parallel_analysis(
        providers=providers_map,
        snapshot=snapshot,
        min_confidence=r_cfg.min_confidence_threshold,
        max_stale_seconds=app_settings.MARKET_DATA_MAX_STALE_SECONDS,
        snapshot_timestamp=now_dt,
        enabled_providers=enabled_keys,
    )

    # Save recommendation snapshot & consensus history (never execute!)
    snap_hash = hashlib.sha256(
        json.dumps({"symbol": sym, "tf": tf, "close_time": ind_tf["close_time"], "ts": now_dt.isoformat()}, sort_keys=True).encode()
    ).hexdigest()
    mkt_ref = MarketDataReference(
        symbol=sym,
        timeframe=tf,
        candle_open_time=datetime.fromtimestamp(ind_tf["open_time"] / 1000.0, tz=timezone.utc),
        candle_close_time=candle_close_dt,
        open_price=ind_tf["open"],
        high_price=ind_tf["high"],
        low_price=ind_tf["low"],
        close_price=ind_tf["close"],
        volume=ind_tf["volume"],
        indicators_json=ind_tf,
        snapshot_hash=snap_hash,
    )
    db.add(mkt_ref)
    db.flush()

    individual_decisions = []
    for p_key in enabled_keys:
        res = consensus.results.get(p_key)
        out = res.output if res else None
        dec = out.decision if out else "NO_TRADE"
        conf = out.confidence if out else 0.0
        reason_txt = (out.technical_analysis if out else None) or (res.error_message if res else "No response")
        individual_decisions.append(
            {
                "provider_key": p_key,
                "model_name": res.model_name if res else "",
                "status": res.status if res else "ERROR",
                "decision": dec,
                "confidence": conf,
                "entry_price": out.entry_price if out else None,
                "stop_loss": out.suggested_stop_loss if out else None,
                "take_profit": out.suggested_take_profit if out else None,
                "reasoning": reason_txt,
                "response_time_ms": res.response_time_ms if res else 0.0,
            }
        )
        db.add(
            AIAnalysis(
                user_id=current_user.id,
                market_data_ref_id=mkt_ref.id,
                provider_key=p_key,
                model_name=res.model_name if res else "unknown",
                symbol=sym,
                decision=dec,
                confidence=conf,
                market_trend=out.market_trend if out else "SIDEWAYS",
                technical_analysis=reason_txt,
                entry_price=out.entry_price if out else None,
                suggested_stop_loss=out.suggested_stop_loss if out else None,
                suggested_take_profit=out.suggested_take_profit if out else None,
                risk_to_reward_ratio=out.risk_to_reward_ratio if out else None,
                supporting_reasons=out.supporting_reasons if out else [],
                reasons_to_avoid=out.reasons_to_avoid if out else [],
                response_time_ms=res.response_time_ms if res else 0.0,
                status=res.status if res else "ERROR",
                error_message=res.error_message if res else None,
                market_data_timestamp=now_dt,
            )
        )

    # Strategy & Risk Validation (read-only check, no order placed)
    open_pos = (
        db.query(Position)
        .filter(Position.user_id == current_user.id, Position.mode == u_set.trading_mode, Position.symbol == sym, Position.status == "OPEN")
        .first()
    )
    held_qty = open_pos.quantity if open_pos else 0.0

    strat_ver = db.query(StrategyVersion).filter(StrategyVersion.is_active.is_(True)).first()
    strat_engine = TechnicalStrategyEngine(strat_ver.config_json if strat_ver else {})

    atr = ind_tf["atr_14"] or (live_price * 0.0025)
    sl_dist = max(atr * r_cfg.atr_stop_loss_multiplier, live_price * 0.002)
    if consensus.final_decision == "SELL":
        sl_px = round(live_price + sl_dist, 6)
        t1_px = round(live_price - (sl_dist * max(r_cfg.min_reward_to_risk, 1.5)), 6)
        t2_px = round(live_price - (sl_dist * 2.5), 6)
    else:
        sl_px = round(live_price - sl_dist, 6)
        t1_px = round(live_price + (sl_dist * max(r_cfg.min_reward_to_risk, 1.5)), 6)
        t2_px = round(live_price + (sl_dist * 2.5), 6)

    strat_ok = False
    risk_ok = False
    final_rec = "NO_TRADE"
    explanation = consensus.rejection_reason or "Market conditions unsuitable."
    rr_ratio = round(r_cfg.min_reward_to_risk, 2)

    if consensus.approved_for_risk:
        if getattr(u_set, "strategy_enabled", True):
            strat_res = strat_engine.validate(
                direction=consensus.final_decision,
                primary_ind=ind_tf,
                htf_5m_ind=ind_5m,
                htf_15m_ind=ind_15m,
                atr_sl_multiplier=r_cfg.atr_stop_loss_multiplier,
                min_net_rr=r_cfg.min_reward_to_risk,
                held_base_qty=held_qty,
            )
        else:
            from app.services.strategy.engine import StrategyValidationResult
            can_dir = consensus.final_decision != "SELL" or held_qty > 0
            strat_res = StrategyValidationResult(
                approved=can_dir,
                direction=consensus.final_decision if can_dir else "NO_TRADE",
                reason="AI-only mode (strategy filter OFF)." if can_dir else "SELL rejected: no Spot asset held.",
                net_rr_ratio=max(r_cfg.min_reward_to_risk, 1.5),
                stop_loss_price=sl_px,
                take_profit_price=t1_px,
                checks={"strategy_bypassed": True},
            )
        strat_ok = strat_res.approved
        rr_ratio = strat_res.net_rr_ratio or rr_ratio
        if not strat_res.approved:
            explanation = strat_res.reason
        else:
            date_key = now_dt.strftime("%Y-%m-%d")
            daily_stat = (
                db.query(DailyRiskStatistic)
                .filter(DailyRiskStatistic.user_id == current_user.id, DailyRiskStatistic.date_key == date_key, DailyRiskStatistic.mode == u_set.trading_mode)
                .first()
            )
            open_positions = (
                db.query(Position)
                .filter(Position.user_id == current_user.id, Position.mode == u_set.trading_mode, Position.status == "OPEN")
                .all()
            )
            cap_used_inr = sum(p.quantity * p.entry_price * usdinr_rate for p in open_positions)
            paper_acct = db.query(PaperTradingRecord).filter(PaperTradingRecord.user_id == current_user.id).first()
            avail_usdt = paper_acct.usdt_balance if paper_acct else 0.0
            if consensus.final_decision == "BUY":
                r_eval = IndependentRiskEngine.validate_and_size_buy(
                    risk_cfg=r_cfg,
                    daily_stat=daily_stat,
                    open_positions_count=len(open_positions),
                    open_positions_for_symbol=1 if open_pos else 0,
                    capital_used_inr=cap_used_inr,
                    available_quote_usdt=avail_usdt,
                    entry_price=live_price,
                    stop_loss_price=strat_res.stop_loss_price or sl_px,
                    take_profit_price=strat_res.take_profit_price or t1_px,
                    ai_confidence=max((d["confidence"] for d in individual_decisions), default=0.0),
                    net_rr_ratio=rr_ratio,
                    usdt_inr_rate=usdinr_rate,
                    symbol_filters=filters,
                    seconds_since_last_trade=None,
                )
                risk_ok = r_eval.approved
                explanation = r_eval.reason
                if r_eval.approved:
                    final_rec = "BUY"
                    sl_px = strat_res.stop_loss_price or sl_px
                    t1_px = strat_res.take_profit_price or t1_px
            else:
                r_eval = IndependentRiskEngine.validate_sell(
                    risk_cfg=r_cfg,
                    held_base_qty=held_qty,
                    requested_qty=held_qty,
                    entry_price=live_price,
                    symbol_filters=filters,
                )
                risk_ok = r_eval.approved
                explanation = r_eval.reason
                if r_eval.approved:
                    final_rec = "SELL"

    cons_row = AIConsensus(
        user_id=current_user.id,
        market_data_ref_id=mkt_ref.id,
        symbol=sym,
        timeframe=tf,
        final_decision=consensus.final_decision,
        unanimous=consensus.unanimous,
        agreement_count=consensus.agreement_count,
        approved_for_risk=consensus.approved_for_risk and strat_ok and risk_ok,
        rejection_reason=None if final_rec != "NO_TRADE" else explanation,
        min_confidence_used=r_cfg.min_confidence_threshold,
        snapshot_hash=snap_hash,
        gemini_decision=consensus.decisions_by_provider.get("gemini", "NO_TRADE"),
        deepseek_decision=consensus.decisions_by_provider.get("deepseek", "NO_TRADE"),
        openai_decision=consensus.decisions_by_provider.get("openai", "NO_TRADE"),
        anthropic_decision=consensus.decisions_by_provider.get("anthropic", "NO_TRADE"),
        meta_decision=consensus.decisions_by_provider.get("meta", "NO_TRADE"),
    )
    db.add(cons_row)
    db.commit()

    trend = "BULLISH" if ind_tf["ema_9"] > ind_tf["ema_21"] > ind_tf["ema_50"] else ("BEARISH" if ind_tf["ema_9"] < ind_tf["ema_21"] < ind_tf["ema_50"] else "SIDEWAYS")
    return {
        "consensus_id": cons_row.id,
        "symbol": sym,
        "asset_class": asset_class,
        "timeframe": tf,
        "final_recommendation": final_rec,
        "ai_consensus_decision": consensus.final_decision,
        "unanimous": consensus.unanimous,
        "agreement_count": consensus.agreement_count,
        "enabled_count": len(enabled_keys),
        "current_price": live_price,
        "usdinr_rate": usdinr_rate,
        "suggested_entry_low": round(live_price * 0.999, 6),
        "suggested_entry_high": round(live_price * 1.001, 6),
        "stop_loss": sl_px,
        "target_1": t1_px,
        "target_2": t2_px,
        "risk_to_reward_ratio": rr_ratio,
        "individual_decisions": individual_decisions,
        "market_trend": trend,
        "volatility_pct": ind_tf["atr_pct"],
        "volume_ratio": ind_tf["volume_ratio"],
        "support": ind_tf["support"],
        "resistance": ind_tf["resistance"],
        "strategy_approved": strat_ok,
        "risk_approved": risk_ok,
        "explanation": explanation,
        "can_execute": final_rec in ("BUY", "SELL"),
        "recommendation_timestamp": now_dt.isoformat(),
        "data_freshness_seconds": freshness_secs,
    }
