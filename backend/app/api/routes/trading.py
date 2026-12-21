import asyncio
import csv
import io
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, record_audit_log
from app.core.security import decrypt_secret, encrypt_secret
from app.db.init_db import provision_user_defaults
from app.db.models import (
    AIConsensus,
    AIProvider,
    AuditLog,
    BacktestResult,
    BinanceConnection,
    DailyRiskStatistic,
    GlobalTradingSettings,
    MarketPaperAccount,
    Notification,
    Order,
    PaperTradingRecord,
    Position,
    RiskConfiguration,
    SystemLog,
    Trade,
    User,
    UserSettings,
    UserSubscription,
    WorkerHealth,
)
from app.db.session import get_db
from app.schemas.trading import (
    BacktestRequest,
    DemoFundRequest,
    EmergencyActionRequest,
    LiveActivationRequest,
    ManualOrderRequest,
    RiskConfigUpdate,
    TradingSettingsUpdate,
)
from app.services.ai.shared import resolve_effective_ai_providers
from app.services.backtest.engine import BacktestEngine
from app.services.binance.client import BinanceSpotClient
from app.services.market.multi_asset import MultiAssetMarketClient, get_live_usdinr_rate, is_multi_asset_symbol
from app.services.notifications.service import NotificationService
from app.services.paper.simulator import PaperTradingSimulator

router = APIRouter(prefix="/api", tags=["Trading & Dashboard"])
_BINANCE_SUMMARY_CACHE: Dict[int, Dict[str, Any]] = {}


@router.get("/dashboard/summary")
async def dashboard_summary(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    r_cfg = db.query(RiskConfiguration).filter(RiskConfiguration.user_id == current_user.id).first()
    paper = db.query(PaperTradingRecord).filter(PaperTradingRecord.user_id == current_user.id).first()

    mode = u_set.trading_mode if u_set else "PAPER"
    active_market = (getattr(u_set, "active_market", None) or "CRYPTO").upper()
    market_selected = bool(getattr(u_set, "market_selected", False)) if u_set else False
    wallet = getattr(u_set, "selected_wallet", "DEMO") if u_set else "DEMO"
    if mode == "LIVE":
        wallet = "BINANCE"
    rate = await get_live_usdinr_rate()
    if u_set and abs((u_set.usdt_inr_rate or 0.0) - rate) > 0.01:
        u_set.usdt_inr_rate = rate
        u_set.usdt_inr_source = "live_market_fx"
        db.commit()

    open_positions = (
        db.query(Position)
        .filter(
            Position.user_id == current_user.id,
            Position.market_type == active_market,
            Position.mode == mode,
            Position.status == "OPEN",
        )
        .all()
    )
    open_orders = (
        db.query(Order)
        .filter(
            Order.user_id == current_user.id,
            Order.market_type == active_market,
            Order.mode == mode,
            Order.status.in_(["NEW", "PARTIALLY_FILLED"]),
        )
        .all()
    )
    trades = (
        db.query(Trade)
        .filter(Trade.user_id == current_user.id, Trade.market_type == active_market, Trade.mode == mode)
        .all()
    )

    today_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    today_trades = [t for t in trades if t.exit_time and t.exit_time.strftime("%Y-%m-%d") == today_key]
    today_realised_inr = sum(t.net_pnl_inr for t in today_trades)
    today_unrealised_inr = sum(p.unrealised_pnl_inr for p in open_positions)
    total_realised_inr = sum(t.net_pnl_inr for t in trades)

    wins = sum(1 for t in trades if t.net_pnl_inr > 0)
    losses = sum(1 for t in trades if t.net_pnl_inr <= 0)
    win_rate = round((wins / len(trades) * 100.0), 2) if trades else 0.0

    used_cap_inr = sum(p.quantity * p.entry_price * rate for p in open_positions)
    actual_spot_balances = []
    actual_usdt_free = 0.0
    binance_account_details = None
    binance_fetch_error = None

    if wallet == "DEMO" and paper:
        avail_inr = round(paper.usdt_balance * rate, 2)
        portfolio_inr = round(avail_inr + used_cap_inr + today_unrealised_inr, 2)
    elif wallet == "BINANCE":
        # Prefer connected LIVE Spot account; fall back to connected TESTNET if LIVE not connected
        b_conn = (
            db.query(BinanceConnection)
            .filter(
                BinanceConnection.user_id == current_user.id,
                BinanceConnection.environment == "live",
                BinanceConnection.status == "CONNECTED",
            )
            .first()
        ) or (
            db.query(BinanceConnection)
            .filter(
                BinanceConnection.user_id == current_user.id,
                BinanceConnection.environment == "testnet",
                BinanceConnection.status == "CONNECTED",
            )
            .first()
        )
        if b_conn:
            is_testnet = b_conn.environment == "testnet"
            cached = _BINANCE_SUMMARY_CACHE.get(current_user.id)
            if cached and (time.time() - cached["ts"]) < 10.0 and cached["env"] == b_conn.environment:
                actual_spot_balances = cached["balances"]
                actual_usdt_free = cached["usdt_free"]
                avail_inr = cached["avail_inr"]
                portfolio_inr = cached["portfolio_inr"]
                binance_account_details = cached["details"]
            else:
                try:
                    client = BinanceSpotClient(
                        api_key=decrypt_secret(b_conn.encrypted_api_key),
                        api_secret=decrypt_secret(b_conn.encrypted_api_secret),
                        testnet=is_testnet,
                        timeout=8.0,
                    )

                    async def _fetch_binance_wallet():
                        balances, all_prices = await asyncio.gather(
                            client.get_balances(),
                            client.get_all_prices(),
                        )
                        usdt_spot = next((b for b in balances if b["asset"] == "USDT" and b.get("wallet_type") == "SPOT"), None)
                        usdt_free = usdt_spot["free"] if usdt_spot else 0.0
                        total_usdt = 0.0
                        for b in balances:
                            if b["total"] <= 0:
                                continue
                            base = b.get("display_asset") or (b["asset"][2:] if b["asset"].startswith("LD") and len(b["asset"]) > 2 else b["asset"])
                            if base in ("USDT", "USDC", "FDUSD", "BUSD", "TUSD"):
                                total_usdt += b["total"]
                            else:
                                px = all_prices.get(f"{base}USDT")
                                if px is not None:
                                    total_usdt += b["total"] * px
                        return balances, usdt_free, total_usdt

                    actual_spot_balances, actual_usdt_free, holdings_usdt = await asyncio.wait_for(
                        _fetch_binance_wallet(), timeout=10.0
                    )
                    avail_inr = round(actual_usdt_free * rate, 2)
                    portfolio_inr = round(holdings_usdt * rate, 2)
                    binance_account_details = {
                        "environment": b_conn.environment.upper(),
                        "key_mask": b_conn.key_mask,
                        "account_type": "SPOT",
                        "can_trade": b_conn.permissions_verified,
                        "can_withdraw": False,
                        "withdrawal_disabled_verified": b_conn.withdrawal_disabled_verified,
                    }
                    _BINANCE_SUMMARY_CACHE[current_user.id] = {
                        "ts": time.time(),
                        "env": b_conn.environment,
                        "balances": actual_spot_balances,
                        "usdt_free": actual_usdt_free,
                        "avail_inr": avail_inr,
                        "portfolio_inr": portfolio_inr,
                        "details": binance_account_details,
                    }
                except Exception as exc:
                    binance_fetch_error = str(exc) or "Binance API timeout"
                    avail_inr = 0.0
                    portfolio_inr = round(used_cap_inr + today_unrealised_inr, 2)
        else:
            binance_fetch_error = "No connected Binance API key found. Please connect in Binance API (/binance)."
            avail_inr = 0.0
            portfolio_inr = 0.0
    else:
        total_cap = r_cfg.trading_capital_inr if r_cfg else 10000.0
        avail_inr = round(max(total_cap - used_cap_inr, 0.0), 2)
        portfolio_inr = round(total_cap + total_realised_inr + today_unrealised_inr, 2)

    util_pct = round((used_cap_inr / portfolio_inr * 100.0), 2) if portfolio_inr > 0 else 0.0

    daily_stat = (
        db.query(DailyRiskStatistic)
        .filter(DailyRiskStatistic.user_id == current_user.id, DailyRiskStatistic.date_key == today_key, DailyRiskStatistic.mode == mode)
        .first()
    )
    max_daily_loss_inr = (r_cfg.trading_capital_inr * r_cfg.max_daily_loss_pct / 100.0) if r_cfg else 200.0
    daily_loss_inr = daily_stat.realised_loss_inr if daily_stat else 0.0
    daily_loss_usage_pct = round(min((daily_loss_inr / max_daily_loss_inr * 100.0), 100.0), 2) if max_daily_loss_inr > 0 else 0.0

    ai_providers = resolve_effective_ai_providers(db, current_user)
    binance_conns = db.query(BinanceConnection).filter(BinanceConnection.user_id == current_user.id).all()
    last_cons = (
        db.query(AIConsensus)
        .filter(AIConsensus.user_id == current_user.id, AIConsensus.market_type == active_market)
        .order_by(AIConsensus.created_at.desc())
        .first()
    )
    last_trade = (
        db.query(Trade)
        .filter(Trade.user_id == current_user.id, Trade.market_type == active_market, Trade.mode == mode)
        .order_by(Trade.exit_time.desc())
        .first()
    )
    mkt_paper = (
        db.query(MarketPaperAccount)
        .filter(MarketPaperAccount.user_id == current_user.id, MarketPaperAccount.market_type == active_market)
        .first()
    )
    worker = db.query(WorkerHealth).filter(WorkerHealth.worker_name == "primary_trading_worker").first()

    return {
        "project_name": u_set.project_name if u_set else "QuorumTrade AI",
        "active_market": active_market,
        "market_selected": market_selected,
        "market_paper_account": {
            "market_type": mkt_paper.market_type,
            "currency": mkt_paper.currency,
            "balance": round(mkt_paper.balance, 2),
            "initial_balance": round(mkt_paper.initial_balance, 2),
            "realised_pnl": round(mkt_paper.realised_pnl, 2),
            "fees_paid": round(mkt_paper.fees_paid, 2),
        }
        if mkt_paper
        else None,
        "selected_wallet": wallet,
        "account_type": "ACTUAL" if wallet == "BINANCE" else "DEMO",
        "account_label": "Binance Wallet" if wallet == "BINANCE" else "Demo Wallet (Virtual)",
        "trading_mode": mode,
        "live_trading_enabled": u_set.live_trading_enabled if u_set else False,
        "bot_status": u_set.bot_status if u_set else "PAUSED",
        "new_trades_blocked": u_set.new_trades_blocked if u_set else False,
        "usdt_inr_rate": rate,
        "portfolio_value_inr": portfolio_inr,
        "available_capital_inr": avail_inr,
        "used_capital_inr": round(used_cap_inr, 2),
        "capital_utilisation_pct": util_pct,
        "today_realised_pnl_inr": round(today_realised_inr, 2),
        "today_unrealised_pnl_inr": round(today_unrealised_inr, 2),
        "total_pnl_inr": round(total_realised_inr, 2),
        "total_trades": len(trades),
        "winning_trades": wins,
        "losing_trades": losses,
        "win_rate_pct": win_rate,
        "active_positions_count": len(open_positions),
        "open_orders_count": len(open_orders),
        "daily_loss_used_inr": round(daily_loss_inr, 2),
        "daily_loss_limit_inr": round(max_daily_loss_inr, 2),
        "daily_loss_usage_pct": daily_loss_usage_pct,
        "weekly_loss_usage_pct": daily_loss_usage_pct,
        "binance_status": next((c.status for c in binance_conns if c.status == "CONNECTED"), "DISCONNECTED"),
        "ai_statuses": [
            {"provider_key": p.provider_key, "display_name": p.display_name, "status": p.status, "enabled": p.enabled}
            for p in ai_providers
        ],
        "last_consensus": {
            "symbol": last_cons.symbol,
            "final_decision": last_cons.final_decision,
            "unanimous": last_cons.unanimous,
            "agreement_count": last_cons.agreement_count,
            "rejection_reason": last_cons.rejection_reason,
            "created_at": last_cons.created_at,
        }
        if last_cons
        else None,
        "last_trade_time": last_trade.exit_time if last_trade else None,
        "worker_status": worker.status if worker else "STOPPED",
        "actual_usdt_free": round(actual_usdt_free, 4),
        "actual_spot_balances": actual_spot_balances,
        "binance_account_details": binance_account_details,
        "binance_fetch_error": binance_fetch_error,
    }


@router.get("/settings/trading")
async def get_trading_settings(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if s:
        live_rate = await get_live_usdinr_rate()
        if abs((s.usdt_inr_rate or 0.0) - live_rate) > 0.01:
            s.usdt_inr_rate = live_rate
            s.usdt_inr_source = "live_market_fx"
            db.commit()
            db.refresh(s)
    return s


@router.put("/settings/trading")
def update_trading_settings(
    payload: TradingSettingsUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    s = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Settings not found.")

    if payload.trading_mode == "LIVE" and not (s.live_trading_enabled and s.live_checks_completed):
        raise HTTPException(
            status_code=400,
            detail="Cannot switch to LIVE mode until live trading is explicitly activated and verified.",
        )

    data = payload.model_dump(exclude_unset=True)
    if "telegram_bot_token" in data:
        token = data.pop("telegram_bot_token")
        if token:
            s.encrypted_telegram_bot_token = encrypt_secret(token.strip())
    if "supported_pairs" in data and data["supported_pairs"] is not None:
        data["supported_pairs"] = [p.strip().upper() for p in data["supported_pairs"] if p.strip()]

    for k, v in data.items():
        setattr(s, k, v)
    db.commit()
    db.refresh(s)
    record_audit_log(db, current_user.id, "UPDATE_TRADING_SETTINGS", "user_settings", str(s.id), request=request)
    return s


@router.post("/settings/live-activate")
def activate_live_mode(
    payload: LiveActivationRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (
        payload.confirm_capital_and_risk
        and payload.confirm_spot_only_no_leverage
        and payload.confirm_india_compliance_responsibility
    ):
        raise HTTPException(status_code=400, detail="All safety and compliance confirmations are required.")

    if not getattr(current_user, "real_trading_allowed", True):
        raise HTTPException(status_code=403, detail="Real trading has been disabled for your account by Super Admin.")

    sub = db.query(UserSubscription).filter(UserSubscription.user_id == current_user.id).first()
    if not sub or not sub.plan or not sub.plan.real_trading_eligible:
        raise HTTPException(
            status_code=403,
            detail="Your current subscription plan (Free Demo) does not include Real Live Trading. Upgrade in Subscription (/subscription).",
        )

    live_conn = (
        db.query(BinanceConnection)
        .filter(
            BinanceConnection.user_id == current_user.id,
            BinanceConnection.environment == "live",
            BinanceConnection.status == "CONNECTED",
            BinanceConnection.withdrawal_disabled_verified.is_(True),
        )
        .first()
    )
    if not live_conn:
        raise HTTPException(
            status_code=400,
            detail="A verified Binance LIVE Spot connection with withdrawals disabled is required first.",
        )

    providers = db.query(AIProvider).filter(AIProvider.user_id == current_user.id, AIProvider.enabled.is_(True)).all()
    if len(providers) < 1 or any(not p.encrypted_api_key for p in providers):
        raise HTTPException(status_code=400, detail="At least 1 enabled AI provider must be configured with a valid API key.")

    s = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    s.live_checks_completed = True
    s.live_trading_enabled = True
    db.commit()
    record_audit_log(db, current_user.id, "ACTIVATE_LIVE_ELIGIBILITY", "user_settings", str(s.id), request=request)
    return {"ok": True, "message": "Live trading eligibility verified. You may now select LIVE mode."}


@router.get("/settings/risk")
def get_risk_config(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(RiskConfiguration).filter(RiskConfiguration.user_id == current_user.id).first()


@router.put("/settings/risk")
def update_risk_config(
    payload: RiskConfigUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    r = db.query(RiskConfiguration).filter(RiskConfiguration.user_id == current_user.id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Risk configuration not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(r, k, v)
    g = db.query(GlobalTradingSettings).first()
    if g:
        r.max_loss_per_trade_pct = min(r.max_loss_per_trade_pct, g.max_global_risk_per_trade_pct)
        r.max_daily_loss_pct = min(r.max_daily_loss_pct, g.max_global_daily_loss_pct)
        r.max_open_positions = min(r.max_open_positions, g.max_global_concurrent_positions)
        r.max_trades_per_day = min(r.max_trades_per_day, g.max_global_daily_trades)
    r.max_deploy_amount_inr = round(r.trading_capital_inr * (r.max_capital_utilisation_pct / 100.0), 2)
    r.min_reserve_balance_inr = round(r.trading_capital_inr - r.max_deploy_amount_inr, 2)
    db.commit()
    db.refresh(r)
    record_audit_log(db, current_user.id, "UPDATE_RISK_CONFIG", "risk_configuration", str(r.id), request=request)
    return r


@router.post("/account/switch")
def switch_account_type(
    account_type: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Switch wallet between DEMO (virtual balance) and BINANCE (connected Binance Spot account)."""
    acct = account_type.strip().upper()
    s = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Settings not found.")
    if acct == "DEMO":
        s.selected_wallet = "DEMO"
        s.trading_mode = "PAPER"
        db.commit()
        record_audit_log(db, current_user.id, "SWITCH_TO_DEMO_WALLET", "user_settings", str(s.id), request=request)
        return {"ok": True, "selected_wallet": "DEMO", "trading_mode": "PAPER"}
    if acct in ("BINANCE", "ACTUAL"):
        b_conn = (
            db.query(BinanceConnection)
            .filter(
                BinanceConnection.user_id == current_user.id,
                BinanceConnection.status == "CONNECTED",
            )
            .first()
        )
        if not b_conn:
            raise HTTPException(
                status_code=400,
                detail="No connected Binance API key found. Please connect your Binance API key in Binance API (/binance) first.",
            )
        s.selected_wallet = "BINANCE"
        if b_conn.environment == "live" and s.live_trading_enabled and s.live_checks_completed:
            s.trading_mode = "LIVE"
        db.commit()
        record_audit_log(db, current_user.id, "SWITCH_TO_BINANCE_WALLET", "user_settings", str(s.id), request=request)
        return {"ok": True, "selected_wallet": "BINANCE", "trading_mode": s.trading_mode}
    raise HTTPException(status_code=400, detail="account_type must be DEMO or BINANCE.")


@router.post("/paper/funds")
async def manage_demo_funds(
    payload: DemoFundRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Add or withdraw virtual funds in Demo (Paper) Wallet using INR (default) or USDT."""
    paper = db.query(PaperTradingRecord).filter(PaperTradingRecord.user_id == current_user.id).first()
    if not paper:
        provision_user_defaults(db, current_user)
        paper = db.query(PaperTradingRecord).filter(PaperTradingRecord.user_id == current_user.id).first()

    rate = await get_live_usdinr_rate()
    usdt_delta = round(payload.amount / rate, 6) if payload.currency == "INR" else round(payload.amount, 6)
    inr_delta = round(payload.amount, 2) if payload.currency == "INR" else round(payload.amount * rate, 2)

    if payload.action == "ADD":
        paper.usdt_balance = round(paper.usdt_balance + usdt_delta, 6)
        paper.initial_usdt_balance = round(paper.initial_usdt_balance + usdt_delta, 6)
    else:
        if paper.usdt_balance < usdt_delta:
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient Demo balance to withdraw ({round(paper.usdt_balance * rate, 2)} INR available).",
            )
        paper.usdt_balance = round(paper.usdt_balance - usdt_delta, 6)
        paper.initial_usdt_balance = round(max(0.0, paper.initial_usdt_balance - usdt_delta), 6)

    db.commit()
    db.refresh(paper)
    record_audit_log(
        db,
        current_user.id,
        f"DEMO_{payload.action}_FUNDS",
        "paper_trading",
        str(paper.id),
        details={"amount": payload.amount, "currency": payload.currency, "usdt_delta": usdt_delta},
        request=request,
    )
    return {
        "ok": True,
        "action": payload.action,
        "amount": payload.amount,
        "currency": payload.currency,
        "usdt_balance": paper.usdt_balance,
        "inr_equivalent": round(paper.usdt_balance * rate, 2),
        "usdt_inr_rate": rate,
    }


@router.post("/manual/order")
async def place_manual_order(
    payload: ManualOrderRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Execute a manual BUY or SELL order in Demo (Paper) or Live Binance Spot mode."""
    import uuid

    sym = payload.symbol.strip().upper()
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    r_cfg = db.query(RiskConfiguration).filter(RiskConfiguration.user_id == current_user.id).first()
    if not u_set or not r_cfg:
        raise HTTPException(status_code=404, detail="User settings not initialized.")

    if payload.side == "BUY" and (r_cfg.emergency_stop_active or u_set.new_trades_blocked):
        raise HTTPException(status_code=400, detail="New trades are blocked or Emergency Stop is active.")

    is_multi = is_multi_asset_symbol(sym)
    rate = await get_live_usdinr_rate()
    if is_multi:
        ma = MultiAssetMarketClient()
        ticker = await ma.get_ticker_summary(sym)
        price = float(ticker["price"])
        filters = ma.get_symbol_filters(sym)
    else:
        pub = BinanceSpotClient(testnet=False)
        price = await pub.get_ticker_price(sym)
        filters = await pub.get_symbol_filters(sym)

    if price <= 0:
        raise HTTPException(status_code=400, detail=f"Invalid live price for {sym}.")

    wallet = getattr(u_set, "selected_wallet", "DEMO")
    is_live_order = wallet == "BINANCE" and u_set.trading_mode == "LIVE"

    if is_live_order:
        if is_multi:
            raise HTTPException(status_code=400, detail="Forex/Commodity orders are only available in Demo/Paper mode.")
        if not payload.confirm_live:
            raise HTTPException(status_code=400, detail="Explicit confirmation is required for live Binance orders.")
        if not (u_set.live_trading_enabled and u_set.live_checks_completed):
            raise HTTPException(status_code=400, detail="Live trading is not activated in settings.")
        b_conn = (
            db.query(BinanceConnection)
            .filter(
                BinanceConnection.user_id == current_user.id,
                BinanceConnection.environment == "live",
                BinanceConnection.status == "CONNECTED",
            )
            .first()
        )
        if not b_conn or not b_conn.permissions_verified:
            raise HTTPException(status_code=400, detail="Connected Live Binance API with Spot trading permission required.")

        client = BinanceSpotClient(
            api_key=decrypt_secret(b_conn.encrypted_api_key),
            api_secret=decrypt_secret(b_conn.encrypted_api_secret),
            testnet=False,
        )
        qty = payload.quantity or ((payload.amount_inr / rate) / price if payload.amount_inr else 0.0)
        if payload.side == "SELL":
            balances = await client.get_balances()
            spot_bal = next(
                (b for b in balances if b["asset"] == filters.base_asset and b.get("wallet_type") == "SPOT"),
                None,
            )
            free_qty = float(spot_bal["free"]) if spot_bal else 0.0
            if free_qty <= 0:
                raise HTTPException(
                    status_code=400,
                    detail=f"No {filters.base_asset} Spot balance in Binance to SELL (Spot-only, no short selling).",
                )
            if qty <= 0 or qty > free_qty:
                qty = free_qty
        qty = filters.round_quantity(qty)
        ok, err_msg = filters.validate_order(qty, price)
        if not ok:
            raise HTTPException(status_code=400, detail=err_msg or "Order failed Binance symbol filter validation.")

        cid = f"MAN_{payload.side}_{uuid.uuid4().hex[:14]}"
        ex_res = await client.place_spot_order(
            symbol=sym,
            side=payload.side,
            order_type="MARKET",
            quantity=qty,
            client_order_id=cid,
        )
        executed_qty = float(ex_res.get("executedQty") or 0.0)
        cumm_quote = float(ex_res.get("cummulativeQuoteQty") or 0.0)
        avg_px = (cumm_quote / executed_qty) if executed_qty > 0 else price
        order = Order(
            user_id=current_user.id,
            mode="LIVE",
            symbol=sym,
            side=payload.side,
            order_type="MARKET",
            status=ex_res.get("status", "NEW"),
            client_order_id=cid,
            exchange_order_id=str(ex_res.get("orderId", "")),
            requested_qty=qty,
            executed_qty=executed_qty,
            requested_price=price,
            avg_fill_price=avg_px,
        )
        db.add(order)
        if payload.side == "BUY" and executed_qty > 0:
            sl = payload.stop_loss or round(avg_px * 0.99, 6)
            tp = payload.take_profit or round(avg_px * 1.02, 6)
            db.add(
                Position(
                    user_id=current_user.id,
                    mode="LIVE",
                    symbol=sym,
                    side="BUY",
                    quantity=executed_qty,
                    entry_price=avg_px,
                    current_price=avg_px,
                    stop_loss_price=sl,
                    take_profit_price=tp,
                    status="OPEN",
                )
            )
        elif payload.side == "SELL" and executed_qty > 0:
            live_pos = (
                db.query(Position)
                .filter(Position.user_id == current_user.id, Position.mode == "LIVE", Position.symbol == sym, Position.status == "OPEN")
                .first()
            )
            if live_pos:
                live_pos.status = "CLOSED"
                live_pos.closed_at = datetime.now(timezone.utc)
        db.commit()
        record_audit_log(db, current_user.id, f"MANUAL_LIVE_{payload.side}", "order", sym, request=request)
        return {"ok": True, "mode": "LIVE", "symbol": sym, "side": payload.side, "executed_qty": executed_qty, "avg_price": avg_px}

    # --- Demo / Paper Manual Execution ---
    sim = PaperTradingSimulator()
    if payload.side == "BUY":
        raw_qty = payload.quantity or ((payload.amount_inr / rate) / price if payload.amount_inr else 0.0)
        qty = filters.round_quantity(raw_qty)
        if qty <= 0:
            raise HTTPException(status_code=400, detail="Enter a valid INR amount or quantity.")
        sl = payload.stop_loss or round(price * 0.99, 6)
        tp = payload.take_profit or round(price * 1.02, 6)
        try:
            pos = sim.execute_buy(
                db=db,
                user_id=current_user.id,
                symbol=sym,
                quantity=qty,
                market_price=price,
                stop_loss=sl,
                take_profit=tp,
                usdt_inr_rate=rate,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        record_audit_log(db, current_user.id, "MANUAL_PAPER_BUY", "position", str(pos.id), request=request)
        return {
            "ok": True,
            "mode": "PAPER",
            "symbol": sym,
            "side": "BUY",
            "position_id": pos.id,
            "quantity": pos.quantity,
            "entry_price": pos.entry_price,
            "stop_loss": sl,
            "take_profit": tp,
        }

    # SELL in Demo/Paper: must hold an open position for this symbol (Spot-only, no shorting)
    open_pos = (
        db.query(Position)
        .filter(Position.user_id == current_user.id, Position.mode == "PAPER", Position.symbol == sym, Position.status == "OPEN")
        .order_by(Position.opened_at.desc())
        .first()
    )
    if not open_pos:
        raise HTTPException(status_code=400, detail=f"No open Demo position found for {sym} to SELL (Spot-only, no short selling).")

    trade = sim.close_position(db, open_pos, price, rate, reason="MANUAL_SELL")
    record_audit_log(db, current_user.id, "MANUAL_PAPER_SELL", "trade", str(trade.id), request=request)
    return {
        "ok": True,
        "mode": "PAPER",
        "symbol": sym,
        "side": "SELL",
        "trade_id": trade.id,
        "quantity": trade.quantity,
        "exit_price": trade.exit_price,
        "net_pnl_inr": trade.net_pnl_inr,
    }


@router.get("/positions")
async def list_positions(
    status: Optional[str] = None,
    mode: Optional[str] = None,
    market_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    active_mode = (mode or (u_set.trading_mode if u_set else "PAPER")).upper()
    active_market = (market_type or (getattr(u_set, "active_market", None) if u_set else "CRYPTO") or "CRYPTO").upper()
    q = db.query(Position).filter(
        Position.user_id == current_user.id,
        Position.market_type == active_market,
        Position.mode == active_mode,
    )
    if status:
        q = q.filter(Position.status == status.upper())
    rows = q.order_by(Position.opened_at.desc()).all()

    rate = await get_live_usdinr_rate()
    prices_map: Dict[str, float] = {}
    if any(p.status == "OPEN" for p in rows):
        try:
            prices_map = await BinanceSpotClient(testnet=False, timeout=5.0).get_all_prices()
        except Exception:
            prices_map = {}

    now_dt = datetime.now(timezone.utc)
    out = []
    for p in rows:
        live_px = prices_map.get(p.symbol, p.current_price or p.entry_price)
        if p.status == "OPEN" and is_multi_asset_symbol(p.symbol):
            try:
                live_px = (await MultiAssetMarketClient(timeout=4.0).get_ticker_summary(p.symbol))["price"]
            except Exception:
                pass
        invested_usdt = round(p.entry_price * p.quantity, 6)
        entry_fee_usdt = round(invested_usdt * 0.001, 6)
        cost_basis_usdt = round(invested_usdt + entry_fee_usdt, 6)
        current_value_usdt = round(live_px * p.quantity, 6)
        est_exit_fee_usdt = round(current_value_usdt * 0.001, 6)
        net_pnl_usdt = round(current_value_usdt - cost_basis_usdt - est_exit_fee_usdt, 6)
        pnl_pct = round((net_pnl_usdt / cost_basis_usdt) * 100.0, 2) if cost_basis_usdt > 0 else 0.0
        opened_dt = p.opened_at if p.opened_at.tzinfo else p.opened_at.replace(tzinfo=timezone.utc)
        duration_secs = max(0, int((now_dt - opened_dt).total_seconds()))

        out.append(
            {
                "id": p.id,
                "user_id": p.user_id,
                "mode": p.mode,
                "symbol": p.symbol,
                "side": p.side,
                "quantity": p.quantity,
                "entry_price": p.entry_price,
                "current_price": live_px,
                "stop_loss_price": p.stop_loss_price,
                "take_profit_price": p.take_profit_price,
                "status": p.status,
                "opened_at": p.opened_at,
                "closed_at": p.closed_at,
                "invested_usdt": invested_usdt,
                "invested_inr": round(invested_usdt * rate, 2),
                "current_value_usdt": current_value_usdt,
                "current_value_inr": round(current_value_usdt * rate, 2),
                "cost_basis_usdt": cost_basis_usdt,
                "estimated_exit_fee_usdt": est_exit_fee_usdt,
                "unrealised_pnl_usdt": net_pnl_usdt,
                "unrealised_pnl_inr": round(net_pnl_usdt * rate, 2),
                "pnl_pct": pnl_pct,
                "usdinr_rate": rate,
                "duration_seconds": duration_secs,
            }
        )
    return out


@router.post("/positions/{position_id}/close")
async def manual_close_position(
    position_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pos = db.query(Position).filter(Position.id == position_id, Position.user_id == current_user.id, Position.status == "OPEN").first()
    if not pos:
        raise HTTPException(status_code=404, detail="Open position not found.")
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    pub = BinanceSpotClient(testnet=False)
    price = await pub.get_ticker_price(pos.symbol)
    if pos.mode == "PAPER":
        rate = await get_live_usdinr_rate()
        trade = PaperTradingSimulator().close_position(db, pos, price, rate, reason="MANUAL_CLOSE")
        record_audit_log(db, current_user.id, "MANUAL_CLOSE_POSITION", "position", str(pos.id), request=request)
        return trade
    raise HTTPException(status_code=400, detail="Manual close for LIVE positions must be reconciled through Binance order API.")


@router.get("/orders")
def list_orders(
    status: Optional[str] = None,
    mode: Optional[str] = None,
    market_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    active_mode = (mode or (u_set.trading_mode if u_set else "PAPER")).upper()
    active_market = (market_type or (getattr(u_set, "active_market", None) if u_set else "CRYPTO") or "CRYPTO").upper()
    q = db.query(Order).filter(
        Order.user_id == current_user.id,
        Order.market_type == active_market,
        Order.mode == active_mode,
    )
    if status:
        q = q.filter(Order.status == status.upper())
    return q.order_by(Order.created_at.desc()).limit(200).all()


@router.get("/trades")
def list_trades(
    mode: Optional[str] = None,
    market_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    active_mode = (mode or (u_set.trading_mode if u_set else "PAPER")).upper()
    active_market = (market_type or (getattr(u_set, "active_market", None) if u_set else "CRYPTO") or "CRYPTO").upper()
    q = db.query(Trade).filter(Trade.user_id == current_user.id, Trade.market_type == active_market)
    if active_mode != "ALL":
        q = q.filter(Trade.mode == active_mode)
    return q.order_by(Trade.exit_time.desc()).limit(200).all()


@router.get("/trades/{trade_id}")
def get_trade_detail(trade_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = db.query(Trade).filter(Trade.id == trade_id, Trade.user_id == current_user.id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Trade not found.")
    consensus = db.query(AIConsensus).filter(AIConsensus.id == t.consensus_id).first() if t.consensus_id else None
    return {"trade": t, "consensus": consensus}


@router.get("/analytics/summary")
def analytics_summary(
    mode: Optional[str] = None,
    market_type: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    active_mode = (mode or (u_set.trading_mode if u_set else "PAPER")).upper()
    active_market = (market_type or (getattr(u_set, "active_market", None) if u_set else "CRYPTO") or "CRYPTO").upper()
    trades = (
        db.query(Trade)
        .filter(Trade.user_id == current_user.id, Trade.market_type == active_market, Trade.mode == active_mode)
        .order_by(Trade.exit_time.asc())
        .all()
    )
    wins = [t for t in trades if t.net_pnl_inr > 0]
    losses = [t for t in trades if t.net_pnl_inr <= 0]
    gross_profit = sum(t.net_pnl_inr for t in wins)
    gross_loss = abs(sum(t.net_pnl_inr for t in losses))
    profit_factor = round(gross_profit / gross_loss, 3) if gross_loss > 0 else (round(gross_profit, 3) if gross_profit > 0 else 0.0)

    by_pair = {}
    for t in trades:
        p = by_pair.setdefault(t.symbol, {"symbol": t.symbol, "trades": 0, "wins": 0, "net_pnl_inr": 0.0, "fees_inr": 0.0})
        p["trades"] += 1
        if t.net_pnl_inr > 0:
            p["wins"] += 1
        p["net_pnl_inr"] = round(p["net_pnl_inr"] + t.net_pnl_inr, 2)
        p["fees_inr"] = round(p["fees_inr"] + t.fees_inr, 2)

    return {
        "total_trades": len(trades),
        "win_rate_pct": round((len(wins) / len(trades) * 100.0), 2) if trades else 0.0,
        "total_net_pnl_inr": round(sum(t.net_pnl_inr for t in trades), 2),
        "total_fees_inr": round(sum(t.fees_inr for t in trades), 2),
        "avg_profit_inr": round(gross_profit / len(wins), 2) if wins else 0.0,
        "avg_loss_inr": round(gross_loss / len(losses), 2) if losses else 0.0,
        "profit_factor": profit_factor,
        "pair_performance": list(by_pair.values()),
    }


@router.get("/analytics/export.csv")
def export_trades_csv(
    mode: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    active_mode = (mode or (u_set.trading_mode if u_set else "PAPER")).upper()
    trades = (
        db.query(Trade)
        .filter(Trade.user_id == current_user.id, Trade.mode == active_mode)
        .order_by(Trade.exit_time.desc())
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "ID", "Mode", "Symbol", "Side", "Entry Price", "Exit Price", "Quantity",
        "Stop Loss", "Take Profit", "Fees (INR)", "Gross PnL (INR)", "Net PnL (INR)",
        "R Multiple", "Status", "Entry Time", "Exit Time",
    ])
    for t in trades:
        writer.writerow([
            t.id, t.mode, t.symbol, t.side, t.entry_price, t.exit_price, t.quantity,
            t.stop_loss, t.take_profit, t.fees_inr, t.gross_pnl_inr, t.net_pnl_inr,
            t.r_multiple, t.execution_status, t.entry_time.isoformat(), t.exit_time.isoformat(),
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=quorumtrade_trades.csv"},
    )


@router.post("/backtest/run")
async def run_backtest(
    payload: BacktestRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pub = BinanceSpotClient(testnet=False)
    candles = await pub.get_klines(payload.symbol.upper(), interval=payload.timeframe, limit=payload.limit)
    u_set = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    r_cfg = db.query(RiskConfiguration).filter(RiskConfiguration.user_id == current_user.id).first()

    bt = BacktestEngine()
    res = bt.run(
        candles=candles,
        symbol=payload.symbol.upper(),
        timeframe=payload.timeframe,
        initial_capital_inr=payload.initial_capital_inr,
        usdt_inr_rate=u_set.usdt_inr_rate if u_set else 85.0,
        risk_per_trade_pct=r_cfg.max_loss_per_trade_pct if r_cfg else 0.5,
        fee_pct=payload.fee_pct,
        slippage_pct=payload.slippage_pct,
        simulate_unanimous_ai=payload.simulate_unanimous_ai,
    )

    row = BacktestResult(
        user_id=current_user.id,
        symbol=res["symbol"],
        timeframe=res["timeframe"],
        start_time=res["start_time"],
        end_time=res["end_time"],
        initial_capital_inr=res["initial_capital_inr"],
        final_capital_inr=res["final_capital_inr"],
        net_pnl_inr=res["net_pnl_inr"],
        total_trades=res["total_trades"],
        winning_trades=res["winning_trades"],
        losing_trades=res["losing_trades"],
        win_rate=res["win_rate"],
        max_drawdown_pct=res["max_drawdown_pct"],
        profit_factor=res["profit_factor"],
        avg_r_multiple=res["avg_r_multiple"],
        total_fees_inr=res["total_fees_inr"],
        config_json=payload.model_dump(),
        trades_json=res["trades"],
        equity_curve_json=res["equity_curve"],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.get("/backtest/results")
def list_backtest_results(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return (
        db.query(BacktestResult)
        .filter(BacktestResult.user_id == current_user.id)
        .order_by(BacktestResult.created_at.desc())
        .limit(20)
        .all()
    )


@router.get("/notifications")
def list_notifications(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(100)
        .all()
    )


@router.post("/notifications/read-all")
def mark_notifications_read(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.user_id == current_user.id, Notification.is_read.is_(False)).update({"is_read": True})
    db.commit()
    return {"ok": True}


@router.get("/logs/system")
def get_system_logs(limit: int = 100, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(SystemLog).order_by(SystemLog.created_at.desc()).limit(limit).all()


@router.get("/logs/audit")
def get_audit_logs(limit: int = 100, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return (
        db.query(AuditLog)
        .filter(AuditLog.user_id == current_user.id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )


@router.get("/paper/status")
async def get_paper_status(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    paper = db.query(PaperTradingRecord).filter(PaperTradingRecord.user_id == current_user.id).first()
    rate = await get_live_usdinr_rate()
    if not paper:
        raise HTTPException(status_code=404, detail="Paper trading account not found.")
    return {
        "usdt_balance": round(paper.usdt_balance, 4),
        "inr_equivalent": round(paper.usdt_balance * rate, 2),
        "initial_usdt_balance": round(paper.initial_usdt_balance, 4),
        "realised_pnl_usdt": round(paper.realised_pnl_usdt, 4),
        "realised_pnl_inr": round(paper.realised_pnl_usdt * rate, 2),
        "fees_paid_usdt": round(paper.fees_paid_usdt, 4),
        "fees_paid_inr": round(paper.fees_paid_usdt * rate, 2),
        "usdt_inr_rate": rate,
    }


@router.post("/paper/reset")
async def reset_paper_account(request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    paper = db.query(PaperTradingRecord).filter(PaperTradingRecord.user_id == current_user.id).first()
    r_cfg = db.query(RiskConfiguration).filter(RiskConfiguration.user_id == current_user.id).first()
    rate = await get_live_usdinr_rate()
    cap_inr = r_cfg.trading_capital_inr if r_cfg else 10000.0
    reset_usdt = round(cap_inr / rate, 4)
    if paper:
        paper.usdt_balance = reset_usdt
        paper.initial_usdt_balance = reset_usdt
        paper.realised_pnl_usdt = 0.0
        paper.fees_paid_usdt = 0.0
        db.commit()
    record_audit_log(db, current_user.id, "RESET_PAPER_ACCOUNT", "paper_trading", str(current_user.id), request=request)
    return {"ok": True, "usdt_balance": reset_usdt, "inr_equivalent": cap_inr}


@router.post("/emergency")
async def emergency_control(
    payload: EmergencyActionRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    destructive = payload.action in ("CANCEL_OPEN_ORDERS", "EMERGENCY_STOP_ALL")
    if destructive and not payload.confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation required for destructive emergency action.")

    s = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    r = db.query(RiskConfiguration).filter(RiskConfiguration.user_id == current_user.id).first()
    if not s or not r:
        raise HTTPException(status_code=404, detail="User configuration not found.")

    if payload.action == "STOP_NEW_TRADES":
        s.new_trades_blocked = True
    elif payload.action == "PAUSE_BOT":
        s.bot_status = "PAUSED"
    elif payload.action == "RESUME_BOT":
        s.bot_status = "RUNNING"
        s.new_trades_blocked = False
        r.emergency_stop_active = False
    elif payload.action == "CANCEL_OPEN_ORDERS":
        # Cancel only non-protective entry orders; never blindly cancel protective SL orders while position is OPEN
        db.query(Order).filter(
            Order.user_id == current_user.id,
            Order.status.in_(["NEW", "PARTIALLY_FILLED"]),
            Order.order_type.in_(["LIMIT", "MARKET"]),
        ).update({"status": "CANCELED"}, synchronize_session=False)
    elif payload.action == "EMERGENCY_STOP_ALL":
        s.bot_status = "EMERGENCY_STOP"
        s.new_trades_blocked = True
        r.emergency_stop_active = True
        s.live_trading_enabled = False

    db.commit()
    record_audit_log(
        db, current_user.id, f"EMERGENCY_{payload.action}", "emergency_control", str(current_user.id),
        details={"reason": payload.reason or ""}, request=request,
    )
    await NotificationService.notify(
        db, current_user.id, f"EMERGENCY_{payload.action}",
        f"Emergency Control: {payload.action}",
        payload.reason or f"Action {payload.action} executed by user.",
        severity="CRITICAL" if destructive else "WARNING",
    )
    return {"ok": True, "action": payload.action, "bot_status": s.bot_status, "new_trades_blocked": s.new_trades_blocked}
