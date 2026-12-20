from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, record_audit_log
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.db.models import AIConsensus, BinanceConnection, User
from app.db.session import get_db
from app.schemas.trading import BinanceConnectionCreate, BinanceConnectionResponse
from app.services.binance.client import BinanceSpotClient
from app.services.market.multi_asset import (
    COMMON_CRYPTO_ITEMS,
    MultiAssetMarketClient,
    get_asset_meta,
    get_live_usdinr_rate,
    is_multi_asset_symbol,
    list_multi_asset_symbols,
)
from app.services.strategy.indicators import candles_to_dataframe, compute_indicators
from app.services.strategy.scanner import MarketScannerService
from app.worker.engine import TradingWorkerEngine

router = APIRouter(prefix="/api/binance", tags=["Binance Spot"])


@router.get("/connections", response_model=List[BinanceConnectionResponse])
def list_connections(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(BinanceConnection).filter(BinanceConnection.user_id == current_user.id).all()
    return [
        BinanceConnectionResponse(
            id=r.id,
            environment=r.environment,
            key_mask=r.key_mask,
            permissions_verified=r.permissions_verified,
            withdrawal_disabled_verified=r.withdrawal_disabled_verified,
            ip_restricted=r.ip_restricted,
            status=r.status,
            last_checked_at=r.last_checked_at,
            last_error=r.last_error,
        )
        for r in rows
    ]


@router.post("/connections", response_model=BinanceConnectionResponse)
async def upsert_connection(
    payload: BinanceConnectionCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    testnet = payload.environment == "testnet"
    client = BinanceSpotClient(api_key=payload.api_key.strip(), api_secret=payload.api_secret.strip(), testnet=testnet)
    status_str = "DISCONNECTED"
    perms_ok = False
    wd_disabled = False
    ip_restr = payload.ip_restricted
    last_err = None

    try:
        restrictions = await client.check_api_restrictions()
        if restrictions.get("enable_withdrawals"):
            raise HTTPException(
                status_code=400,
                detail="SECURITY REJECTED: Binance API key has withdrawal permissions enabled. Disable withdrawals first.",
            )
        perms_ok = bool(restrictions.get("can_trade", True))
        wd_disabled = True
        ip_restr = ip_restr or bool(restrictions.get("ip_restrict", False))
        status_str = "CONNECTED"
    except HTTPException:
        raise
    except Exception as exc:
        last_err = str(exc)
        status_str = "ERROR"

    conn = (
        db.query(BinanceConnection)
        .filter(BinanceConnection.user_id == current_user.id, BinanceConnection.environment == payload.environment)
        .first()
    )
    if not conn:
        conn = BinanceConnection(
            user_id=current_user.id,
            environment=payload.environment,
            encrypted_api_key=encrypt_secret(payload.api_key.strip()),
            encrypted_api_secret=encrypt_secret(payload.api_secret.strip()),
            key_mask=mask_secret(payload.api_key.strip()),
        )
        db.add(conn)
    else:
        conn.encrypted_api_key = encrypt_secret(payload.api_key.strip())
        conn.encrypted_api_secret = encrypt_secret(payload.api_secret.strip())
        conn.key_mask = mask_secret(payload.api_key.strip())

    conn.permissions_verified = perms_ok
    conn.withdrawal_disabled_verified = wd_disabled
    conn.ip_restricted = ip_restr
    conn.status = status_str
    conn.last_checked_at = datetime.now(timezone.utc)
    conn.last_error = last_err
    db.commit()
    db.refresh(conn)

    record_audit_log(
        db, current_user.id, "UPSERT_BINANCE_CONNECTION", "binance_connection", payload.environment,
        details={"status": status_str, "withdrawal_disabled_verified": wd_disabled}, request=request,
    )
    return BinanceConnectionResponse(
        id=conn.id,
        environment=conn.environment,
        key_mask=conn.key_mask,
        permissions_verified=conn.permissions_verified,
        withdrawal_disabled_verified=conn.withdrawal_disabled_verified,
        ip_restricted=conn.ip_restricted,
        status=conn.status,
        last_checked_at=conn.last_checked_at,
        last_error=conn.last_error,
    )


@router.post("/connections/{environment}/test")
async def test_connection(
    environment: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = (
        db.query(BinanceConnection)
        .filter(BinanceConnection.user_id == current_user.id, BinanceConnection.environment == environment)
        .first()
    )
    if not conn:
        raise HTTPException(status_code=404, detail=f"No Binance {environment} connection configured.")

    client = BinanceSpotClient(
        api_key=decrypt_secret(conn.encrypted_api_key),
        api_secret=decrypt_secret(conn.encrypted_api_secret),
        testnet=(environment == "testnet"),
    )
    try:
        restrictions = await client.check_api_restrictions()
        if restrictions.get("enable_withdrawals"):
            conn.status = "ERROR"
            conn.withdrawal_disabled_verified = False
            conn.last_error = "Withdrawals permission is enabled! Disable immediately."
            db.commit()
            return {"ok": False, "error": conn.last_error}
        conn.status = "CONNECTED"
        conn.permissions_verified = bool(restrictions.get("can_trade", True))
        conn.withdrawal_disabled_verified = True
        conn.last_checked_at = datetime.now(timezone.utc)
        conn.last_error = None
        db.commit()
        return {"ok": True, "restrictions": restrictions}
    except Exception as exc:
        conn.status = "ERROR"
        conn.last_checked_at = datetime.now(timezone.utc)
        conn.last_error = str(exc)
        db.commit()
        return {"ok": False, "error": str(exc)}


@router.get("/balances")
async def get_balances(
    environment: str = "testnet",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = (
        db.query(BinanceConnection)
        .filter(BinanceConnection.user_id == current_user.id, BinanceConnection.environment == environment)
        .first()
    )
    if not conn:
        return {"connected": False, "balances": []}
    client = BinanceSpotClient(
        api_key=decrypt_secret(conn.encrypted_api_key),
        api_secret=decrypt_secret(conn.encrypted_api_secret),
        testnet=(environment == "testnet"),
    )
    try:
        balances = await client.get_balances()
        return {"connected": True, "environment": environment, "balances": balances}
    except Exception as exc:
        return {"connected": False, "environment": environment, "error": str(exc), "balances": []}


@router.get("/symbols")
async def list_all_spot_symbols(
    q: str = "",
    quote: str = "",
    asset_class: str = "",
    limit: int = 100,
):
    """Return active Binance Spot, Forex, and Commodity symbols (with common pairs prioritized)."""
    ac = asset_class.strip().upper()
    query_str = q.strip()
    quote_str = quote.strip().upper()

    if ac in ("FOREX", "COMMODITY"):
        items = list_multi_asset_symbols(asset_class=ac, search=query_str or None)
        return {"total": len(items), "symbols": items[: max(1, min(limit, 500))]}

    # When no search query is entered and viewing ALL markets, show curated common items first (5-7 per category)
    if not query_str and not quote_str and ac in ("", "ALL"):
        forex_items = list_multi_asset_symbols(asset_class="FOREX")[:6]
        comm_items = list_multi_asset_symbols(asset_class="COMMODITY")[:5]
        combined = COMMON_CRYPTO_ITEMS + forex_items + comm_items
        return {"total": len(combined), "symbols": combined}

    client = BinanceSpotClient(testnet=False)
    try:
        crypto_items = await client.get_all_spot_symbols(
            quote_asset=quote_str or None,
            search=query_str or None,
        )
        for item in crypto_items:
            item["asset_class"] = "CRYPTO"
        if not query_str:
            common_syms = {x["symbol"] for x in COMMON_CRYPTO_ITEMS}
            top_common = [x for x in COMMON_CRYPTO_ITEMS if not quote_str or x["quote_asset"] == quote_str]
            rest = [x for x in crypto_items if x["symbol"] not in common_syms]
            crypto_items = top_common + rest
        multi_items = (
            list_multi_asset_symbols(search=query_str or None)
            if (ac in ("", "ALL") and not quote_str)
            else []
        )
        combined = multi_items + crypto_items
        return {"total": len(combined), "symbols": combined[: max(1, min(limit, 500))]}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to fetch market symbols: {exc}")


@router.get("/movers")
async def get_market_movers(
    quote: str = "USDT",
    q: str = "",
    sort_by: str = "pct_change",
    timeframe: str = "1m",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return Top 5 Gainers, Losers, High Fluctuation, High Volume & Scalping Opportunities."""
    try:
        data = await MarketScannerService().get_market_movers(
            quote=quote,
            search=q,
            sort_by=sort_by,
            timeframe=timeframe,
        )
        # Attach real latest AI consensus (never fabricate!) for scalping opportunities
        for opp in data.get("scalping_opportunities", []):
            cons = (
                db.query(AIConsensus)
                .filter(AIConsensus.user_id == current_user.id, AIConsensus.symbol == opp["symbol"])
                .order_by(AIConsensus.created_at.desc())
                .first()
            )
            if cons:
                opp["ai_consensus"] = {
                    "final_decision": cons.final_decision,
                    "unanimous": cons.unanimous,
                    "approved_for_risk": cons.approved_for_risk,
                    "gemini": cons.gemini_decision,
                    "deepseek": cons.deepseek_decision,
                    "openai": cons.openai_decision,
                    "anthropic": cons.anthropic_decision,
                    "meta": cons.meta_decision,
                    "created_at": cons.created_at,
                }
            else:
                opp["ai_consensus"] = None
        return data
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Market movers error: {exc}")


@router.get("/scanner")
async def scan_market_scalping(limit: int = 8):
    """Stage 1: Scan all Binance USDT Spot pairs and rank top technical scalping setups."""
    try:
        candidates = await MarketScannerService().scan_top_scalping_candidates(top_n=max(1, min(limit, 20)))
        return {"count": len(candidates), "candidates": candidates}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Market scanner error: {exc}")


@router.post("/scanner/evaluate-best")
async def evaluate_best_scalp_setup(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stage 1 + Stage 2: Find the #1 scalping setup across Binance and evaluate it with enabled AI(s) & Risk Engine."""
    candidates = await MarketScannerService().scan_top_scalping_candidates(top_n=3)
    if not candidates:
        return {"status": "NO_TRADE", "reason": "No liquid scalping setups found right now."}
    best = candidates[0]
    res = await TradingWorkerEngine().process_symbol_cycle(db, current_user, best["symbol"], force_evaluate=True)
    return {"best_candidate": best, "evaluation": res}


@router.get("/market/{symbol}")
async def get_market_data(symbol: str, interval: str = "1m", limit: int = 120):
    sym = symbol.upper()
    usdinr_rate = await get_live_usdinr_rate()
    if is_multi_asset_symbol(sym):
        ma_client = MultiAssetMarketClient()
        try:
            bundle = await ma_client.get_market_bundle(sym, interval=interval, limit=limit)
            candles = bundle["candles"]
            ticker = bundle["ticker"]
            meta = get_asset_meta(sym) or {}
            df = candles_to_dataframe(candles, closed_only=True)
            indicators = compute_indicators(df) if len(df) >= 55 else {}
            return {
                "symbol": sym,
                "asset_class": meta.get("asset_class", "FOREX"),
                "display_name": meta.get("display_name", sym),
                "interval": interval,
                "price": ticker["price"],
                "usdinr_rate": usdinr_rate,
                "price_change_pct": ticker["price_change_pct"],
                "high_24h": ticker["high_24h"],
                "low_24h": ticker["low_24h"],
                "volume_24h": ticker["volume_24h"],
                "candles": candles,
                "indicators": indicators,
            }
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Multi-asset market data error: {exc}")

    client = BinanceSpotClient(testnet=False)
    try:
        candles = await client.get_klines(sym, interval=interval, limit=limit)
        ticker = await client.get_24hr_ticker(sym)
        df = candles_to_dataframe(candles, closed_only=True)
        indicators = compute_indicators(df) if len(df) >= 55 else {}
        return {
            "symbol": sym,
            "asset_class": "CRYPTO",
            "interval": interval,
            "price": float(ticker["lastPrice"]),
            "usdinr_rate": usdinr_rate,
            "price_change_pct": float(ticker["priceChangePercent"]),
            "high_24h": float(ticker["highPrice"]),
            "low_24h": float(ticker["lowPrice"]),
            "volume_24h": float(ticker["volume"]),
            "candles": candles,
            "indicators": indicators,
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Binance market data error: {exc}")
