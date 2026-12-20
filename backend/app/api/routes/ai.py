from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, record_audit_log
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.db.init_db import provision_user_defaults
from app.db.models import AIAnalysis, AIConsensus, AIModelConfig, AIProvider, Order, Position, Trade, TradingSignal, User
from app.db.session import get_db
from app.schemas.trading import AIProviderResponse, AIProviderUpdate
from app.services.ai.consensus import REQUIRED_PROVIDERS, UnanimousConsensusEngine
from app.services.ai.shared import resolve_effective_ai_providers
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
