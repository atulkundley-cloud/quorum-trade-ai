import asyncio
import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, record_audit_log, require_super_admin
from app.db.init_db import ensure_saas_defaults, provision_user_defaults
from app.db.models import (
    AIConsensus,
    GlobalMarketConfig,
    MarketPaperAccount,
    Order,
    Position,
    Trade,
    User,
    UserSettings,
)
from app.db.session import get_db
from app.core.security import decrypt_secret
from app.services.ai.consensus import UnanimousConsensusEngine
from app.services.ai.shared import resolve_effective_ai_providers
from app.services.markets.forex_engine import FOREX_PAIRS, ForexMarketEngine
from app.services.markets.indian_engine import INDIAN_INDICES, IndianMarketEngine

router = APIRouter(tags=["Multi-Market Intelligence"])

indian_engine = IndianMarketEngine()
forex_engine = ForexMarketEngine()

VALID_MARKETS = {"INDIAN", "FOREX", "CRYPTO"}


class MarketSelectRequest(BaseModel):
    market_type: str


class MarketPreferencesUpdate(BaseModel):
    active_market: Optional[str] = None
    enabled_markets: Optional[List[str]] = None
    indian_default_index: Optional[str] = None
    indian_trading_style: Optional[str] = None
    indian_timeframe: Optional[str] = None
    forex_default_pair: Optional[str] = None
    forex_timeframe: Optional[str] = None
    paper_capital_indian_inr: Optional[float] = None
    paper_capital_forex_usd: Optional[float] = None


class IndianAnalyzeRequest(BaseModel):
    index_key: str = "NIFTY"
    timeframe: str = "5m"
    style: str = "SCALPING"
    allow_three_of_four: bool = False


class IndianBacktestRequest(BaseModel):
    index_key: str = "NIFTY"
    timeframe: str = "5m"
    initial_capital_inr: float = 100000.0
    slippage_pct: float = 0.05


class IndianChatRequest(BaseModel):
    message: str
    index_key: str = "NIFTY"
    timeframe: str = "5m"


class IndianPaperFundRequest(BaseModel):
    amount_inr: float
    action: str = "ADD"  # ADD | WITHDRAW | RESET


class IndianPaperOrderRequest(BaseModel):
    index_key: str = "NIFTY"
    symbol: str
    option_type: str = "CE"  # CE | PE
    strike: float = 0.0
    expiry: str = ""
    side: str = "BUY"
    lots: int = 1
    lot_size: int = 25
    entry_price: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None


class ForexAnalyzeRequest(BaseModel):
    pair_key: str = "EURUSD"
    timeframe: str = "5m"


class ForexPaperOrderRequest(BaseModel):
    pair_key: str = "EURUSD"
    side: str = "BUY"  # BUY | SELL
    units: float = 1000.0
    entry_price: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None


class AdminMarketUpdate(BaseModel):
    enabled: Optional[bool] = None
    provider_name: Optional[str] = None
    supported_instruments: Optional[List[str]] = None
    scoring_weights: Optional[Dict[str, Any]] = None
    risk_overrides: Optional[Dict[str, Any]] = None


def _ensure_market_accounts(db: Session, user_id: int) -> None:
    defaults = [
        ("INDIAN", "INR", 100000.0),
        ("FOREX", "USD", 1000.0),
        ("CRYPTO", "USDT", 120.0),
    ]
    created = False
    for mkt, ccy, bal in defaults:
        existing = (
            db.query(MarketPaperAccount)
            .filter(MarketPaperAccount.user_id == user_id, MarketPaperAccount.market_type == mkt)
            .first()
        )
        if not existing:
            db.add(
                MarketPaperAccount(
                    user_id=user_id,
                    market_type=mkt,
                    currency=ccy,
                    balance=bal,
                    initial_balance=bal,
                )
            )
            created = True
    if created:
        db.commit()


@router.get("/api/markets/state")
def get_market_state(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ensure_saas_defaults(db)
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if not u_set:
        provision_user_defaults(db, current_user)
        u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    _ensure_market_accounts(db, current_user.id)

    configs = db.query(GlobalMarketConfig).all()
    accounts = db.query(MarketPaperAccount).filter(MarketPaperAccount.user_id == current_user.id).all()
    active_market = (u_set.active_market or "CRYPTO").upper()
    if active_market not in VALID_MARKETS:
        active_market = "CRYPTO"

    return {
        "active_market": active_market,
        "market_selected": bool(getattr(u_set, "market_selected", False)),
        "enabled_markets": getattr(u_set, "enabled_markets", ["INDIAN", "FOREX", "CRYPTO"]),
        "market_preferences": getattr(u_set, "market_preferences", {}),
        "global_markets": [
            {
                "market_type": c.market_type,
                "display_name": c.display_name,
                "enabled": c.enabled,
                "provider_name": c.provider_name,
                "supported_instruments": c.supported_instruments,
                "scoring_weights": c.scoring_weights,
                "risk_overrides": c.risk_overrides,
            }
            for c in configs
        ],
        "paper_accounts": {
            a.market_type: {
                "currency": a.currency,
                "balance": round(a.balance, 2),
                "initial_balance": round(a.initial_balance, 2),
                "realised_pnl": round(a.realised_pnl, 2),
                "fees_paid": round(a.fees_paid, 2),
            }
            for a in accounts
        },
    }


@router.post("/api/markets/select")
def select_market(
    payload: MarketSelectRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mkt = payload.market_type.upper().strip()
    if mkt not in VALID_MARKETS:
        raise HTTPException(status_code=400, detail="Invalid market_type. Must be INDIAN, FOREX, or CRYPTO.")

    ensure_saas_defaults(db)
    cfg = db.query(GlobalMarketConfig).filter(GlobalMarketConfig.market_type == mkt).first()
    if cfg and not cfg.enabled:
        raise HTTPException(status_code=403, detail=f"{cfg.display_name} is currently disabled by administrator.")

    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if not u_set:
        provision_user_defaults(db, current_user)
        u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    _ensure_market_accounts(db, current_user.id)

    prev = u_set.active_market
    u_set.active_market = mkt
    u_set.market_selected = True
    db.commit()

    record_audit_log(
        db,
        current_user.id,
        "MARKET_SELECTED",
        "UserSettings",
        str(current_user.id),
        {"previous_market": prev, "active_market": mkt},
        request,
    )
    return {"status": "ok", "active_market": mkt, "market_selected": True}


@router.put("/api/markets/preferences")
def update_market_preferences(
    payload: MarketPreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if not u_set:
        raise HTTPException(status_code=404, detail="User settings not found")
    _ensure_market_accounts(db, current_user.id)

    prefs = dict(getattr(u_set, "market_preferences", None) or {})
    if payload.active_market and payload.active_market.upper() in VALID_MARKETS:
        u_set.active_market = payload.active_market.upper()
        u_set.market_selected = True
    if payload.enabled_markets is not None:
        valid = [m.upper() for m in payload.enabled_markets if m.upper() in VALID_MARKETS]
        if valid:
            u_set.enabled_markets = valid
    for key in (
        "indian_default_index",
        "indian_trading_style",
        "indian_timeframe",
        "forex_default_pair",
        "forex_timeframe",
    ):
        val = getattr(payload, key)
        if val is not None:
            prefs[key] = val
    u_set.market_preferences = prefs

    if payload.paper_capital_indian_inr is not None and payload.paper_capital_indian_inr > 0:
        acc = (
            db.query(MarketPaperAccount)
            .filter(MarketPaperAccount.user_id == current_user.id, MarketPaperAccount.market_type == "INDIAN")
            .first()
        )
        if acc:
            acc.balance = float(payload.paper_capital_indian_inr)
            acc.initial_balance = float(payload.paper_capital_indian_inr)

    if payload.paper_capital_forex_usd is not None and payload.paper_capital_forex_usd > 0:
        acc = (
            db.query(MarketPaperAccount)
            .filter(MarketPaperAccount.user_id == current_user.id, MarketPaperAccount.market_type == "FOREX")
            .first()
        )
        if acc:
            acc.balance = float(payload.paper_capital_forex_usd)
            acc.initial_balance = float(payload.paper_capital_forex_usd)

    db.commit()
    return {
        "status": "ok",
        "active_market": u_set.active_market,
        "enabled_markets": u_set.enabled_markets,
        "market_preferences": u_set.market_preferences,
    }


# ---------------------------------------------------------------------------
# INDIAN STOCK MARKET ENDPOINTS
# ---------------------------------------------------------------------------


@router.get("/api/markets/indian/overview")
async def indian_overview(current_user: User = Depends(get_current_user)):
    return await indian_engine.get_market_overview()


@router.get("/api/markets/indian/chart/{index_key}")
async def indian_chart(
    index_key: str,
    interval: str = "5m",
    limit: int = 120,
    current_user: User = Depends(get_current_user),
):
    key = index_key.upper().strip()
    if key not in INDIAN_INDICES:
        raise HTTPException(status_code=400, detail=f"Unsupported Indian index: {index_key}")
    data = await indian_engine.get_index_candles_and_quote(key, interval=interval, limit=min(limit, 240))
    data["technicals"] = indian_engine.compute_indian_technicals(data.get("candles") or [])
    return data


@router.get("/api/markets/indian/option-chain/{index_key}")
async def indian_option_chain(
    index_key: str,
    expiry: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    key = index_key.upper().strip()
    if key not in INDIAN_INDICES:
        raise HTTPException(status_code=400, detail=f"Unsupported Indian index: {index_key}")
    return await indian_engine.get_option_chain(key, expiry=expiry)


@router.post("/api/markets/indian/analyze")
async def indian_analyze(
    payload: IndianAnalyzeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    key = payload.index_key.upper().strip()
    if key not in INDIAN_INDICES:
        raise HTTPException(status_code=400, detail=f"Unsupported Indian index: {payload.index_key}")
    result = await indian_engine.analyze_index_signal(
        key,
        timeframe=payload.timeframe,
        style=payload.style,
        db=db,
        user=current_user,
        allow_three_of_four=payload.allow_three_of_four,
    )

    dec = result.get("decision", "NO TRADE")
    opinions = result.get("ai_opinions") or {}
    db.add(
        AIConsensus(
            user_id=current_user.id,
            market_type="INDIAN",
            symbol=f"{key} {result.get('strike_price', '')} {result.get('option_type', '')}".strip()[:20],
            timeframe=payload.timeframe,
            final_decision=dec,
            unanimous=dec in ("BUY CE", "BUY PE"),
            agreement_count=4 if dec in ("BUY CE", "BUY PE") else 0,
            approved_for_risk=dec in ("BUY CE", "BUY PE"),
            rejection_reason="" if dec in ("BUY CE", "BUY PE") else result.get("risk_assessment", ""),
            snapshot_hash=hashlib.sha256(f"INDIAN:{key}:{payload.timeframe}:{result.get('generated_at', '')}".encode()).hexdigest(),
            gemini_decision=str((opinions.get("gemini") or {}).get("decision", dec))[:20],
            deepseek_decision=str((opinions.get("deepseek") or {}).get("decision", dec))[:20],
            openai_decision=str((opinions.get("openai") or {}).get("decision", dec))[:20],
            anthropic_decision=str((opinions.get("anthropic") or {}).get("decision", dec))[:20],
        )
    )
    db.commit()
    return result


@router.get("/api/markets/indian/opportunities")
async def indian_opportunities(
    timeframe: str = "5m",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return await indian_engine.rank_indian_opportunities(timeframe=timeframe, db=db, user=current_user)


@router.post("/api/markets/indian/reevaluate")
async def indian_reevaluate(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    updates = await indian_engine.reevaluate_indian_recommendations(db, current_user.id)
    return {"checked": True, "updates": updates}


@router.post("/api/markets/indian/backtest")
async def indian_backtest(
    payload: IndianBacktestRequest,
    current_user: User = Depends(get_current_user),
):
    key = payload.index_key.upper().strip()
    if key not in INDIAN_INDICES:
        raise HTTPException(status_code=400, detail=f"Unsupported Indian index: {payload.index_key}")
    chart = await indian_engine.get_index_candles_and_quote(key, interval=payload.timeframe, limit=240)
    return indian_engine.backtest_indian_strategy(
        chart.get("candles") or [],
        index_key=key,
        timeframe=payload.timeframe,
        initial_capital_inr=payload.initial_capital_inr,
        slippage_pct=payload.slippage_pct,
    )


@router.post("/api/markets/indian/chat")
async def indian_market_chat(
    payload: IndianChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    question = (payload.message or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="Please enter a question.")
    key = payload.index_key.upper().strip()
    if key not in INDIAN_INDICES:
        key = "NIFTY"

    chart_task = indian_engine.get_index_candles_and_quote(key, interval=payload.timeframe, limit=80)
    oc_task = indian_engine.get_option_chain(key)
    ov_task = indian_engine.get_market_overview()
    chart_res, oc_res, ov_res = await asyncio.gather(chart_task, oc_task, ov_task, return_exceptions=True)

    spot = float(chart_res.get("price") or 0.0) if not isinstance(chart_res, Exception) else 0.0
    tech = indian_engine.compute_indian_technicals(chart_res.get("candles") or []) if not isinstance(chart_res, Exception) else {}
    oc = oc_res if not isinstance(oc_res, Exception) else {"status": "DATA UNAVAILABLE"}
    ov = ov_res if not isinstance(ov_res, Exception) else {}

    context = {
        "index": INDIAN_INDICES[key]["name"],
        "timeframe": payload.timeframe,
        "spot_price": spot,
        "change_pct": chart_res.get("change_pct") if not isinstance(chart_res, Exception) else 0.0,
        "session": ov.get("session"),
        "india_vix": ov.get("india_vix"),
        "technicals": {
            "ema_9": tech.get("ema_9"),
            "ema_20": tech.get("ema_20"),
            "ema_50": tech.get("ema_50"),
            "ema_200": tech.get("ema_200"),
            "rsi_14": tech.get("rsi_14"),
            "macd_hist": tech.get("macd_hist"),
            "vwap": tech.get("vwap"),
            "atr_14": tech.get("atr_14"),
            "cpr": tech.get("cpr"),
            "pdh": tech.get("pdh"),
            "pdl": tech.get("pdl"),
            "breakout_signal": tech.get("breakout_signal"),
        },
        "option_chain": {
            "status": oc.get("status"),
            "selected_expiry": oc.get("selected_expiry"),
            "atm_strike": oc.get("atm_strike"),
            "pcr": oc.get("pcr"),
            "max_pain": oc.get("max_pain"),
            "highest_call_oi": oc.get("highest_call_oi"),
            "highest_put_oi": oc.get("highest_put_oi"),
        },
    }

    # Try user's enabled AI providers first (no fabricated LLM replies!)
    providers = resolve_effective_ai_providers(db, current_user)
    preferred_order = ("gemini", "openai", "deepseek", "anthropic", "meta")
    prov_map = {p.provider_key: p for p in providers if p.enabled and p.encrypted_api_key}
    for pk in preferred_order:
        p = prov_map.get(pk)
        if not p:
            continue
        try:
            api_key = decrypt_secret(p.encrypted_api_key)
            inst = UnanimousConsensusEngine.build_provider(
                provider_key=pk,
                api_key=api_key,
                model_name=p.model_name,
                timeout_seconds=min(20, p.timeout_seconds or 15),
                max_retries=1,
                temperature=0.3,
            )
            prompt = (
                "You are a senior Indian Stock Market & Index Options research analyst inside QuorumTrade AI. "
                "Answer the user's question clearly, concisely, and practically in the SAME language the user used "
                "(Hinglish if they ask in Hinglish/Hindi, English if English). "
                "Use ONLY the live market numbers below; never invent prices or guarantee profits. "
                "Return valid JSON only: {\"reply\": \"your concise structured answer\"}\n\n"
                f"Live Market Data:\n{json.dumps(context, default=str)}\n\n"
                f"User Question: {question}"
            )
            raw = await asyncio.wait_for(inst._call_api(prompt), timeout=20)
            reply_text = raw
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict) and parsed.get("reply"):
                    reply_text = str(parsed["reply"])
            except Exception:
                pass
            return {
                "reply": reply_text.strip(),
                "source": f"ai:{pk}",
                "model": p.model_name,
                "context_snapshot": context,
            }
        except Exception:
            continue

    # Honest quantitative fallback when no AI key is configured/available
    trend_txt = "Bullish" if (tech.get("ema_9", 0) > tech.get("ema_20", 0) and spot > tech.get("vwap", spot)) else (
        "Bearish" if (tech.get("ema_9", 0) < tech.get("ema_20", 0) and spot < tech.get("vwap", spot)) else "Sideways / Mixed"
    )
    pcr_txt = f"PCR {oc.get('pcr')} | Max Pain {oc.get('max_pain')}" if oc.get("status") == "LIVE" else "Option Chain abhi unavailable hai"
    res_txt = f"Resistance (PDH): ₹{tech.get('pdh')} | Support (PDL): ₹{tech.get('pdl')}" if tech.get("pdh") else ""
    fallback = (
        f"📊 **{INDIAN_INDICES[key]['name']} Live Snapshot (₹{spot:,.2f})**\n"
        f"• **Trend ({payload.timeframe}):** {trend_txt} (EMA 9: {tech.get('ema_9')}, EMA 20: {tech.get('ema_20')}, VWAP: {tech.get('vwap')}, RSI: {tech.get('rsi_14')})\n"
        f"• **Key Levels:** {res_txt}\n"
        f"• **Option Chain:** {pcr_txt}\n"
        f"• **India VIX:** {ov.get('india_vix') if ov.get('india_vix') is not None else 'N/A'}\n"
        f"• **Note:** Abhi koi active AI API key configured nahi thi (ya timeout hui), isliye ye direct quantitative live analysis hai. Detailed AI conversational reply ke liye AI Config mein key enable karein."
    )
    return {
        "reply": fallback,
        "source": "quant_engine",
        "model": "quantitative-snapshot",
        "context_snapshot": context,
    }


@router.post("/api/markets/indian/paper/fund")
def indian_paper_fund(
    payload: IndianPaperFundRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_market_accounts(db, current_user.id)
    acc = (
        db.query(MarketPaperAccount)
        .filter(MarketPaperAccount.user_id == current_user.id, MarketPaperAccount.market_type == "INDIAN")
        .first()
    )
    if not acc:
        raise HTTPException(status_code=404, detail="Indian paper account not found")
    act = payload.action.upper().strip()
    if act == "RESET":
        bal = max(1000.0, float(payload.amount_inr or 100000.0))
        acc.balance = bal
        acc.initial_balance = bal
        acc.realised_pnl = 0.0
        acc.fees_paid = 0.0
    elif act == "ADD":
        if payload.amount_inr <= 0:
            raise HTTPException(status_code=400, detail="Amount must be positive")
        acc.balance += float(payload.amount_inr)
        acc.initial_balance += float(payload.amount_inr)
    elif act == "WITHDRAW":
        if payload.amount_inr <= 0 or payload.amount_inr > acc.balance:
            raise HTTPException(status_code=400, detail="Invalid withdraw amount")
        acc.balance -= float(payload.amount_inr)
    else:
        raise HTTPException(status_code=400, detail="Invalid action. Use ADD, WITHDRAW, or RESET.")
    db.commit()
    return {
        "status": "ok",
        "balance_inr": round(acc.balance, 2),
        "initial_balance_inr": round(acc.initial_balance, 2),
    }


@router.post("/api/markets/indian/paper/order")
def indian_paper_order(
    payload: IndianPaperOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_market_accounts(db, current_user.id)
    acc = (
        db.query(MarketPaperAccount)
        .filter(MarketPaperAccount.user_id == current_user.id, MarketPaperAccount.market_type == "INDIAN")
        .first()
    )
    if not acc:
        raise HTTPException(status_code=404, detail="Indian paper account not found")
    if payload.lots <= 0 or payload.entry_price <= 0:
        raise HTTPException(status_code=400, detail="Lots and entry_price must be positive")

    qty = float(payload.lots * max(1, payload.lot_size))
    notional = qty * payload.entry_price
    brokerage = 20.0 + notional * 0.0005  # ₹20 flat + exchange/STT estimate
    order_side = (payload.side or "BUY").upper().strip()
    if order_side not in ("BUY", "SELL"):
        order_side = "BUY"
    opt_type = (payload.option_type or "CE").upper().strip()
    side_tag = f"{order_side}_{opt_type}"[:10]

    # For SELL, use realistic simulated margin (notional * 3.5 capped min ₹25k) OR credit premium if closing matching position
    if order_side == "BUY":
        required_cash = notional + brokerage
    else:
        required_cash = max(25000.0, notional * 3.5) + brokerage

    if required_cash > acc.balance:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient Indian Paper Balance (Required ₹{required_cash:,.2f}, Available ₹{acc.balance:,.2f})",
        )

    acc.balance -= required_cash
    acc.fees_paid += brokerage

    default_sl = round(payload.entry_price * (0.85 if order_side == "BUY" else 1.25), 2)
    default_tp = round(payload.entry_price * (1.25 if order_side == "BUY" else 0.70), 2)
    sl_price = payload.stop_loss if payload.stop_loss and payload.stop_loss > 0 else default_sl
    tp_price = payload.take_profit if payload.take_profit and payload.take_profit > 0 else default_tp

    order = Order(
        user_id=current_user.id,
        market_type="INDIAN",
        mode="PAPER",
        symbol=payload.symbol[:20],
        side=side_tag,
        order_type="MARKET",
        status="FILLED",
        client_order_id=f"IN_{uuid.uuid4().hex[:16]}",
        requested_qty=qty,
        executed_qty=qty,
        requested_price=payload.entry_price,
        avg_fill_price=payload.entry_price,
        stop_price=sl_price,
        take_profit_price=tp_price,
        commission=brokerage,
        commission_asset="INR",
        raw_response_json={
            "index": payload.index_key,
            "strike": payload.strike,
            "option_type": opt_type,
            "order_side": order_side,
            "expiry": payload.expiry,
            "lots": payload.lots,
            "margin_locked": required_cash - brokerage,
        },
    )
    db.add(order)
    pos = Position(
        user_id=current_user.id,
        market_type="INDIAN",
        mode="PAPER",
        symbol=payload.symbol[:20],
        side=side_tag,
        quantity=qty,
        entry_price=payload.entry_price,
        current_price=payload.entry_price,
        stop_loss_price=sl_price,
        take_profit_price=tp_price,
        status="OPEN",
    )
    db.add(pos)
    db.commit()
    db.refresh(pos)

    return {
        "status": "FILLED",
        "position_id": pos.id,
        "symbol": pos.symbol,
        "quantity": qty,
        "entry_price": payload.entry_price,
        "brokerage_inr": round(brokerage, 2),
        "remaining_balance_inr": round(acc.balance, 2),
    }


@router.post("/api/markets/indian/paper/close/{position_id}")
def indian_paper_close(
    position_id: int,
    exit_price: float,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pos = (
        db.query(Position)
        .filter(
            Position.id == position_id,
            Position.user_id == current_user.id,
            Position.market_type == "INDIAN",
            Position.status == "OPEN",
        )
        .first()
    )
    if not pos:
        raise HTTPException(status_code=404, detail="Open Indian paper position not found")
    if exit_price <= 0:
        raise HTTPException(status_code=400, detail="exit_price must be positive")

    acc = (
        db.query(MarketPaperAccount)
        .filter(MarketPaperAccount.user_id == current_user.id, MarketPaperAccount.market_type == "INDIAN")
        .first()
    )
    is_short = pos.side.upper().startswith("SELL")
    notional_entry = pos.quantity * pos.entry_price
    proceeds = pos.quantity * exit_price
    entry_fee = 20.0 + notional_entry * 0.0005
    exit_fee = 20.0 + proceeds * 0.0008
    gross_pnl = (pos.entry_price - exit_price) * pos.quantity if is_short else (exit_price - pos.entry_price) * pos.quantity
    net_pnl = gross_pnl - entry_fee - exit_fee

    if acc:
        if is_short:
            margin_released = max(25000.0, notional_entry * 3.5)
            acc.balance += max(0.0, margin_released + gross_pnl - exit_fee)
        else:
            acc.balance += max(0.0, proceeds - exit_fee)
        acc.realised_pnl += net_pnl
        acc.fees_paid += exit_fee

    pos.status = "CLOSED"
    pos.current_price = exit_price
    pos.unrealised_pnl_inr = 0.0
    pos.closed_at = datetime.now(timezone.utc)

    trade = Trade(
        user_id=current_user.id,
        market_type="INDIAN",
        position_id=pos.id,
        mode="PAPER",
        symbol=pos.symbol,
        side=pos.side,
        entry_price=pos.entry_price,
        exit_price=exit_price,
        quantity=pos.quantity,
        stop_loss=pos.stop_loss_price,
        take_profit=pos.take_profit_price,
        fees_usdt=round((entry_fee + exit_fee) / 85.0, 4),
        fees_inr=round(entry_fee + exit_fee, 2),
        gross_pnl_usdt=round(gross_pnl / 85.0, 4),
        gross_pnl_inr=round(gross_pnl, 2),
        net_pnl_usdt=round(net_pnl / 85.0, 4),
        net_pnl_inr=round(net_pnl, 2),
        ai_consensus_summary="Indian Market Paper Execution",
        execution_status="CLOSED",
        entry_time=pos.opened_at,
        exit_time=datetime.now(timezone.utc),
    )
    db.add(trade)
    db.commit()
    return {"status": "CLOSED", "net_pnl_inr": round(net_pnl, 2), "balance_inr": round(acc.balance, 2) if acc else 0.0}


# ---------------------------------------------------------------------------
# FOREX MARKET ENDPOINTS
# ---------------------------------------------------------------------------


@router.get("/api/markets/forex/overview")
async def forex_overview(current_user: User = Depends(get_current_user)):
    return await forex_engine.get_overview()


@router.get("/api/markets/forex/chart/{pair_key}")
async def forex_chart(
    pair_key: str,
    interval: str = "5m",
    limit: int = 120,
    current_user: User = Depends(get_current_user),
):
    key = pair_key.upper().replace("/", "").strip()
    if key not in FOREX_PAIRS:
        raise HTTPException(status_code=400, detail=f"Unsupported Forex pair: {pair_key}")
    return await forex_engine.get_pair_data(key, interval=interval, limit=min(limit, 240))


@router.post("/api/markets/forex/analyze")
async def forex_analyze(
    payload: ForexAnalyzeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    key = payload.pair_key.upper().replace("/", "").strip()
    if key not in FOREX_PAIRS:
        raise HTTPException(status_code=400, detail=f"Unsupported Forex pair: {payload.pair_key}")
    result = await forex_engine.analyze_pair(key, timeframe=payload.timeframe)

    dec = result.get("decision", "NO TRADE")
    db.add(
        AIConsensus(
            user_id=current_user.id,
            market_type="FOREX",
            symbol=result.get("pair", key)[:20],
            timeframe=payload.timeframe,
            final_decision=dec,
            unanimous=dec in ("BUY", "SELL"),
            agreement_count=4 if dec in ("BUY", "SELL") else 0,
            approved_for_risk=dec in ("BUY", "SELL"),
            rejection_reason="" if dec in ("BUY", "SELL") else result.get("market_analysis", ""),
            snapshot_hash=hashlib.sha256(f"FOREX:{key}:{payload.timeframe}".encode()).hexdigest(),
            gemini_decision=dec,
            deepseek_decision=dec,
            openai_decision=dec,
            anthropic_decision=dec,
        )
    )
    db.commit()
    return result


@router.post("/api/markets/forex/paper/order")
def forex_paper_order(
    payload: ForexPaperOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_market_accounts(db, current_user.id)
    acc = (
        db.query(MarketPaperAccount)
        .filter(MarketPaperAccount.user_id == current_user.id, MarketPaperAccount.market_type == "FOREX")
        .first()
    )
    if not acc:
        raise HTTPException(status_code=404, detail="Forex paper account not found")
    if payload.units <= 0 or payload.entry_price <= 0:
        raise HTTPException(status_code=400, detail="units and entry_price must be positive")

    # Simulated 1:10 micro-margin allocation in USD for paper testing
    margin_required = max(10.0, (payload.units * payload.entry_price) * 0.05)
    spread_cost = payload.units * 0.00015
    if margin_required + spread_cost > acc.balance:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient Forex Paper Margin (Required ${margin_required + spread_cost:,.2f}, Available ${acc.balance:,.2f})",
        )

    acc.balance -= margin_required + spread_cost
    acc.fees_paid += spread_cost

    key = payload.pair_key.upper().replace("/", "").strip()
    meta = FOREX_PAIRS.get(key, {"symbol": key})
    sl_price = payload.stop_loss if payload.stop_loss and payload.stop_loss > 0 else round(payload.entry_price * 0.995, 5)
    tp_price = payload.take_profit if payload.take_profit and payload.take_profit > 0 else round(payload.entry_price * 1.01, 5)

    order = Order(
        user_id=current_user.id,
        market_type="FOREX",
        mode="PAPER",
        symbol=meta["symbol"][:20],
        side=payload.side.upper()[:10],
        order_type="MARKET",
        status="FILLED",
        client_order_id=f"FX_{uuid.uuid4().hex[:16]}",
        requested_qty=payload.units,
        executed_qty=payload.units,
        requested_price=payload.entry_price,
        avg_fill_price=payload.entry_price,
        stop_price=sl_price,
        take_profit_price=tp_price,
        commission=spread_cost,
        commission_asset="USD",
    )
    db.add(order)
    pos = Position(
        user_id=current_user.id,
        market_type="FOREX",
        mode="PAPER",
        symbol=meta["symbol"][:20],
        side=payload.side.upper()[:10],
        quantity=payload.units,
        entry_price=payload.entry_price,
        current_price=payload.entry_price,
        stop_loss_price=sl_price,
        take_profit_price=tp_price,
        status="OPEN",
    )
    db.add(pos)
    db.commit()
    db.refresh(pos)
    return {
        "status": "FILLED",
        "position_id": pos.id,
        "symbol": pos.symbol,
        "units": payload.units,
        "margin_allocated_usd": round(margin_required, 2),
        "remaining_balance_usd": round(acc.balance, 2),
    }


@router.post("/api/markets/forex/paper/close/{position_id}")
async def forex_paper_close(
    position_id: int,
    exit_price: Optional[float] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pos = (
        db.query(Position)
        .filter(
            Position.id == position_id,
            Position.user_id == current_user.id,
            Position.market_type == "FOREX",
            Position.status == "OPEN",
        )
        .first()
    )
    if not pos:
        raise HTTPException(status_code=404, detail="Open Forex paper position not found")

    if exit_price is None or exit_price <= 0:
        key = pos.symbol.replace("/", "")
        data = await forex_engine.get_pair_data(key, interval="5m", limit=10)
        exit_price = float(data.get("price") or pos.entry_price)

    acc = (
        db.query(MarketPaperAccount)
        .filter(MarketPaperAccount.user_id == current_user.id, MarketPaperAccount.market_type == "FOREX")
        .first()
    )
    margin_released = max(10.0, (pos.quantity * pos.entry_price) * 0.05)
    direction = 1.0 if pos.side.upper() == "BUY" else -1.0
    if "JPY" in pos.symbol:
        gross_pnl = ((exit_price - pos.entry_price) * direction * pos.quantity) / max(1.0, exit_price)
    else:
        gross_pnl = (exit_price - pos.entry_price) * direction * pos.quantity
    spread_fee = pos.quantity * 0.00015
    net_pnl = gross_pnl - spread_fee

    if acc:
        acc.balance += max(0.0, margin_released + gross_pnl)
        acc.realised_pnl += net_pnl

    pos.status = "CLOSED"
    pos.current_price = exit_price
    pos.unrealised_pnl_usdt = 0.0
    pos.closed_at = datetime.now(timezone.utc)

    trade = Trade(
        user_id=current_user.id,
        market_type="FOREX",
        position_id=pos.id,
        mode="PAPER",
        symbol=pos.symbol,
        side=pos.side,
        entry_price=pos.entry_price,
        exit_price=exit_price,
        quantity=pos.quantity,
        stop_loss=pos.stop_loss_price,
        take_profit=pos.take_profit_price,
        fees_usdt=round(spread_fee, 4),
        fees_inr=round(spread_fee * 85.0, 2),
        gross_pnl_usdt=round(gross_pnl, 4),
        gross_pnl_inr=round(gross_pnl * 85.0, 2),
        net_pnl_usdt=round(net_pnl, 4),
        net_pnl_inr=round(net_pnl * 85.0, 2),
        ai_consensus_summary="Forex Paper Execution",
        execution_status="CLOSED",
        entry_time=pos.opened_at,
        exit_time=datetime.now(timezone.utc),
    )
    db.add(trade)
    db.commit()
    return {"status": "CLOSED", "net_pnl_usd": round(net_pnl, 2), "balance_usd": round(acc.balance, 2) if acc else 0.0}


# ---------------------------------------------------------------------------
# ADMIN MARKET MANAGEMENT ENDPOINTS
# ---------------------------------------------------------------------------


@router.get("/api/admin/markets")
def admin_list_markets(admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    ensure_saas_defaults(db)
    configs = db.query(GlobalMarketConfig).all()
    return [
        {
            "market_type": c.market_type,
            "display_name": c.display_name,
            "enabled": c.enabled,
            "provider_name": c.provider_name,
            "supported_instruments": c.supported_instruments,
            "scoring_weights": c.scoring_weights,
            "risk_overrides": c.risk_overrides,
            "updated_at": c.updated_at.isoformat() if c.updated_at else None,
        }
        for c in configs
    ]


@router.put("/api/admin/markets/{market_type}")
def admin_update_market(
    market_type: str,
    payload: AdminMarketUpdate,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    mkt = market_type.upper().strip()
    if mkt not in VALID_MARKETS:
        raise HTTPException(status_code=400, detail="Invalid market_type")
    ensure_saas_defaults(db)
    cfg = db.query(GlobalMarketConfig).filter(GlobalMarketConfig.market_type == mkt).first()
    if not cfg:
        raise HTTPException(status_code=404, detail="Market config not found")

    if payload.enabled is not None:
        cfg.enabled = payload.enabled
    if payload.provider_name is not None:
        cfg.provider_name = payload.provider_name
    if payload.supported_instruments is not None:
        cfg.supported_instruments = payload.supported_instruments
    if payload.scoring_weights is not None:
        cfg.scoring_weights = payload.scoring_weights
    if payload.risk_overrides is not None:
        cfg.risk_overrides = payload.risk_overrides
    db.commit()

    record_audit_log(
        db,
        admin.id,
        "ADMIN_MARKET_CONFIG_UPDATED",
        "GlobalMarketConfig",
        mkt,
        {"market_type": mkt, "enabled": cfg.enabled, "provider_name": cfg.provider_name},
        request,
    )
    return {"status": "ok", "market_type": cfg.market_type, "enabled": cfg.enabled}
