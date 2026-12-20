import asyncio
import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decrypt_secret
from app.db.models import (
    AIAnalysis,
    AIConsensus,
    AIModelConfig,
    AIProvider,
    BinanceConnection,
    DailyRiskStatistic,
    GlobalTradingSettings,
    MarketDataReference,
    Order,
    OrderFill,
    PaperTradingRecord,
    PnLRecord,
    Position,
    RiskConfiguration,
    StrategyVersion,
    SystemLog,
    Trade,
    TradingSignal,
    User,
    UserSettings,
    UserSubscription,
    WorkerHealth,
)
from app.db.session import SessionLocal
from app.services.ai.consensus import REQUIRED_PROVIDERS, UnanimousConsensusEngine
from app.services.ai.shared import resolve_effective_ai_providers
from app.services.binance.client import BinanceSpotClient
from app.services.market.multi_asset import MultiAssetMarketClient, get_asset_meta, is_multi_asset_symbol
from app.services.notifications.service import NotificationService
from app.services.paper.simulator import PaperTradingSimulator
from app.services.risk.engine import IndependentRiskEngine
from app.services.strategy.engine import TechnicalStrategyEngine
from app.services.strategy.indicators import candles_to_dataframe, compute_indicators
from app.services.strategy.scanner import MarketScannerService


def log_system(db: Session, level: str, component: str, message: str, details: Optional[Dict[str, Any]] = None) -> None:
    db.add(SystemLog(level=level, component=component, message=message, details_json=details or {}))
    db.commit()


class TradingWorkerEngine:
    """
    Continuously running 20-step automated Spot trading engine.
    Supports PAPER (default) and LIVE modes with strict 4/4 AI consensus & independent risk engine.
    """

    def __init__(self) -> None:
        self.consensus_engine = UnanimousConsensusEngine()
        self.risk_engine = IndependentRiskEngine()
        self.paper_sim = PaperTradingSimulator()
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def _get_binance_client(self, db: Session, user_id: int, testnet: bool) -> Optional[BinanceSpotClient]:
        env = "testnet" if testnet else "live"
        conn = (
            db.query(BinanceConnection)
            .filter(BinanceConnection.user_id == user_id, BinanceConnection.environment == env)
            .first()
        )
        if not conn:
            return None
        api_key = decrypt_secret(conn.encrypted_api_key)
        api_secret = decrypt_secret(conn.encrypted_api_secret)
        return BinanceSpotClient(api_key=api_key, api_secret=api_secret, testnet=testnet)

    async def reconcile_open_orders_and_positions(self, db: Session, user_id: int, mode: str) -> None:
        """Step 0 / Restart safety: reconcile any NEW/PARTIALLY_FILLED orders with Binance before acting."""
        if mode != "LIVE":
            return
        client = self._get_binance_client(db, user_id, testnet=False)
        if not client:
            return
        pending = (
            db.query(Order)
            .filter(
                Order.user_id == user_id,
                Order.mode == "LIVE",
                Order.status.in_(["NEW", "PARTIALLY_FILLED"]),
            )
            .all()
        )
        for order in pending:
            try:
                remote = await client.get_order(order.symbol, client_order_id=order.client_order_id)
                order.status = remote.get("status", order.status)
                order.executed_qty = float(remote.get("executedQty", order.executed_qty))
                cumm_quote = float(remote.get("cummulativeQuoteQty", 0.0))
                if order.executed_qty > 0 and cumm_quote > 0:
                    order.avg_fill_price = cumm_quote / order.executed_qty
                db.commit()
            except Exception as exc:
                log_system(db, "WARNING", "reconciliation", f"Failed to reconcile order {order.client_order_id}: {exc}")

    async def _execute_live_sell(
        self,
        db: Session,
        pos: Position,
        exit_market_price: float,
        usdt_inr_rate: float,
        reason: str,
        individual_decisions: Optional[Dict[str, str]] = None,
    ) -> Optional[Trade]:
        live_client = self._get_binance_client(db, pos.user_id, testnet=False)
        if not live_client:
            return None
        filters = await live_client.get_symbol_filters(pos.symbol)
        balances = await live_client.get_balances()
        base_bal = next((b for b in balances if b["asset"] == filters.base_asset), None)
        held_qty = base_bal["free"] if base_bal else 0.0
        sell_qty = filters.round_quantity(min(pos.quantity, held_qty))
        if sell_qty <= 0:
            log_system(db, "WARNING", "live_sell", f"Insufficient {filters.base_asset} Spot balance to close {pos.symbol}.")
            return None

        cid = f"QT_SELL_{uuid.uuid4().hex[:16]}"
        resp = await live_client.place_spot_order(
            symbol=pos.symbol, side="SELL", order_type="MARKET", quantity=sell_qty, client_order_id=cid
        )
        exec_qty = float(resp.get("executedQty", 0.0))
        cumm_quote = float(resp.get("cummulativeQuoteQty", 0.0))
        fill_price = (cumm_quote / exec_qty) if exec_qty > 0 else exit_market_price
        fees_usdt = sum(float(f.get("commission", 0.0)) for f in resp.get("fills", []) if f.get("commissionAsset") == "USDT")

        exit_order = Order(
            user_id=pos.user_id,
            position_id=pos.id,
            consensus_id=pos.consensus_id,
            mode="LIVE",
            symbol=pos.symbol,
            side="SELL",
            order_type="MARKET",
            status=resp.get("status", "FILLED"),
            client_order_id=cid,
            exchange_order_id=str(resp.get("orderId", "")),
            requested_qty=sell_qty,
            executed_qty=exec_qty,
            requested_price=exit_market_price,
            avg_fill_price=fill_price,
            commission=fees_usdt,
            commission_asset="USDT",
            raw_response_json=resp,
        )
        db.add(exit_order)
        db.flush()

        pos.status = "CLOSED"
        pos.current_price = fill_price
        pos.unrealised_pnl_usdt = 0.0
        pos.unrealised_pnl_inr = 0.0
        pos.closed_at = datetime.now(timezone.utc)

        gross_usdt = (fill_price - pos.entry_price) * (exec_qty or sell_qty)
        net_usdt = gross_usdt - fees_usdt
        risk_dist = abs(pos.entry_price - pos.stop_loss_price)
        r_mult = ((fill_price - pos.entry_price) / risk_dist) if risk_dist > 0 else 0.0

        trade = Trade(
            user_id=pos.user_id,
            position_id=pos.id,
            consensus_id=pos.consensus_id,
            mode="LIVE",
            symbol=pos.symbol,
            side="BUY",
            entry_price=pos.entry_price,
            exit_price=fill_price,
            quantity=exec_qty or sell_qty,
            stop_loss=pos.stop_loss_price,
            take_profit=pos.take_profit_price,
            entry_time=pos.opened_at,
            exit_time=pos.closed_at,
            fees_usdt=round(fees_usdt, 6),
            fees_inr=round(fees_usdt * usdt_inr_rate, 2),
            gross_pnl_usdt=round(gross_usdt, 6),
            gross_pnl_inr=round(gross_usdt * usdt_inr_rate, 2),
            net_pnl_usdt=round(net_usdt, 6),
            net_pnl_inr=round(net_usdt * usdt_inr_rate, 2),
            r_multiple=round(r_mult, 3),
            individual_decisions_json=individual_decisions or {},
            execution_status=reason,
        )
        db.add(trade)
        db.commit()
        db.refresh(trade)
        return trade

    async def monitor_open_positions(self, db: Session, user_id: int, settings: UserSettings, risk_cfg: RiskConfiguration) -> None:
        """Step 18: Monitor open positions for SL/TP/Trailing/Break-even in PAPER mode (and price tracking in LIVE)."""
        open_positions = (
            db.query(Position)
            .filter(Position.user_id == user_id, Position.mode == settings.trading_mode, Position.status == "OPEN")
            .all()
        )
        if not open_positions:
            return

        pub_client = BinanceSpotClient(testnet=False)
        ma_client = MultiAssetMarketClient()
        for pos in open_positions:
            try:
                if is_multi_asset_symbol(pos.symbol):
                    live_price = (await ma_client.get_ticker_summary(pos.symbol))["price"]
                else:
                    live_price = await pub_client.get_ticker_price(pos.symbol)
                pos.current_price = live_price
                pos.unrealised_pnl_usdt = round((live_price - pos.entry_price) * pos.quantity, 6)
                pos.unrealised_pnl_inr = round(pos.unrealised_pnl_usdt * settings.usdt_inr_rate, 2)

                # Break-even & Trailing stop updates
                risk_dist = pos.entry_price - pos.stop_loss_price
                if risk_cfg.break_even_enabled and not pos.break_even_moved and risk_dist > 0:
                    if (live_price - pos.entry_price) >= (risk_dist * risk_cfg.break_even_trigger_r):
                        pos.stop_loss_price = pos.entry_price
                        pos.break_even_moved = True

                if risk_cfg.trailing_stop_enabled:
                    new_trail = round(live_price * (1.0 - risk_cfg.trailing_stop_pct / 100.0), 6)
                    if pos.trailing_stop_price is None or new_trail > pos.trailing_stop_price:
                        pos.trailing_stop_price = new_trail
                        if new_trail > pos.stop_loss_price:
                            pos.stop_loss_price = new_trail

                db.commit()

                if settings.trading_mode == "PAPER":
                    if live_price <= pos.stop_loss_price:
                        trade = self.paper_sim.close_position(db, pos, live_price, settings.usdt_inr_rate, reason="STOP_LOSS")
                        await NotificationService.notify(
                            db, user_id, "STOP_LOSS_TRIGGERED", f"Stop-Loss Hit: {pos.symbol}",
                            f"Closed {pos.quantity} {pos.symbol} at {trade.exit_price}. Net P&L: ₹{trade.net_pnl_inr:.2f}",
                            severity="WARNING",
                        )
                    elif live_price >= pos.take_profit_price:
                        trade = self.paper_sim.close_position(db, pos, live_price, settings.usdt_inr_rate, reason="TAKE_PROFIT")
                        await NotificationService.notify(
                            db, user_id, "TAKE_PROFIT_TRIGGERED", f"Take-Profit Hit: {pos.symbol}",
                            f"Closed {pos.quantity} {pos.symbol} at {trade.exit_price}. Net P&L: ₹{trade.net_pnl_inr:.2f}",
                            severity="INFO",
                        )
                elif settings.trading_mode == "LIVE":
                    if live_price <= pos.stop_loss_price:
                        trade = await self._execute_live_sell(db, pos, live_price, settings.usdt_inr_rate, reason="STOP_LOSS")
                        if trade:
                            await NotificationService.notify(
                                db, user_id, "STOP_LOSS_TRIGGERED", f"LIVE Stop-Loss Hit: {pos.symbol}",
                                f"Sold {trade.quantity} {pos.symbol} @ {trade.exit_price}. Net P&L: ₹{trade.net_pnl_inr:.2f}",
                                severity="WARNING",
                            )
                    elif live_price >= pos.take_profit_price:
                        trade = await self._execute_live_sell(db, pos, live_price, settings.usdt_inr_rate, reason="TAKE_PROFIT")
                        if trade:
                            await NotificationService.notify(
                                db, user_id, "TAKE_PROFIT_TRIGGERED", f"LIVE Take-Profit Hit: {pos.symbol}",
                                f"Sold {trade.quantity} {pos.symbol} @ {trade.exit_price}. Net P&L: ₹{trade.net_pnl_inr:.2f}",
                                severity="INFO",
                            )
            except Exception as exc:
                log_system(db, "ERROR", "position_monitor", f"Error monitoring position {pos.id}: {exc}")

    async def process_symbol_cycle(
        self,
        db: Session,
        user: User,
        symbol: str,
        force_evaluate: bool = False,
    ) -> Dict[str, Any]:
        """Executes the exact 20-step automated trade execution flow for a single symbol."""
        app_settings = get_settings()
        settings = db.query(UserSettings).filter(UserSettings.user_id == user.id).first()
        risk_cfg = db.query(RiskConfiguration).filter(RiskConfiguration.user_id == user.id).first()
        if not settings or not risk_cfg:
            return {"symbol": symbol, "status": "NO_TRADE", "reason": "User settings or risk config missing."}

        can_execute = (
            settings.bot_status == "RUNNING"
            and not settings.new_trades_blocked
            and not risk_cfg.emergency_stop_active
        )
        if not can_execute and not force_evaluate:
            return {"symbol": symbol, "status": "NO_TRADE", "reason": f"Bot status is {settings.bot_status} / new trades blocked."}

        global_cfg = db.query(GlobalTradingSettings).first()
        if global_cfg and (global_cfg.global_kill_switch or global_cfg.global_trading_paused):
            return {"symbol": symbol, "status": "NO_TRADE", "reason": "Platform-wide trading pause / kill switch is active."}

        if getattr(user, "is_suspended", False) or not user.is_active:
            return {"symbol": symbol, "status": "NO_TRADE", "reason": "User account is suspended or inactive."}

        if settings.trading_mode == "LIVE":
            if not getattr(user, "real_trading_allowed", True):
                return {"symbol": symbol, "status": "NO_TRADE", "reason": "Real trading disabled for user by admin."}
            sub = db.query(UserSubscription).filter(UserSubscription.user_id == user.id).first()
            if not sub or not sub.plan or not sub.plan.real_trading_eligible:
                return {"symbol": symbol, "status": "NO_TRADE", "reason": "Subscription plan does not allow LIVE trading."}

        if settings.trading_mode == "LIVE" and not (settings.live_trading_enabled and settings.live_checks_completed):
            return {"symbol": symbol, "status": "NO_TRADE", "reason": "LIVE trading is not explicitly enabled and verified."}

        # Step 1: Receive live market data (Crypto via Binance, Forex/Commodity via MultiAssetMarketClient)
        tf = settings.primary_timeframe or "1m"
        is_multi = is_multi_asset_symbol(symbol)
        asset_meta = get_asset_meta(symbol) if is_multi else None
        asset_class = asset_meta["asset_class"] if asset_meta else "CRYPTO"

        if is_multi and settings.trading_mode == "LIVE":
            return {
                "symbol": symbol,
                "status": "NO_TRADE",
                "reason": "Forex/Commodity live broker not connected; switch to PAPER/DEMO mode to trade Forex & Commodities.",
            }

        try:
            if is_multi:
                ma_client = MultiAssetMarketClient()
                klines_1m = await ma_client.get_klines(symbol, interval=tf, limit=120)
                klines_5m = await ma_client.get_klines(symbol, interval="5m", limit=100)
                klines_15m = await ma_client.get_klines(symbol, interval="15m", limit=100)
                symbol_filters = ma_client.get_symbol_filters(symbol)
            else:
                pub_client = BinanceSpotClient(testnet=False)
                klines_1m = await pub_client.get_klines(symbol, interval=tf, limit=120)
                klines_5m = await pub_client.get_klines(symbol, interval="5m", limit=100)
                klines_15m = await pub_client.get_klines(symbol, interval="15m", limit=100)
                symbol_filters = await pub_client.get_symbol_filters(symbol)
        except Exception as exc:
            log_system(db, "ERROR", "market_data", f"Failed fetching market klines for {symbol}: {exc}")
            return {"symbol": symbol, "status": "NO_TRADE", "reason": f"Market data unavailable: {exc}"}

        # Step 2 & 3: Generate market snapshot (closed candles only) & calculate technical indicators
        df_1m = candles_to_dataframe(klines_1m, closed_only=True)
        df_5m = candles_to_dataframe(klines_5m, closed_only=True)
        df_15m = candles_to_dataframe(klines_15m, closed_only=True)

        ind_1m = compute_indicators(df_1m)
        ind_5m = compute_indicators(df_5m)
        ind_15m = compute_indicators(df_15m)

        candle_close_dt = datetime.fromtimestamp(ind_1m["close_time"] / 1000.0, tz=timezone.utc)
        now_dt = datetime.now(timezone.utc)
        if (now_dt - candle_close_dt).total_seconds() > app_settings.MARKET_DATA_MAX_STALE_SECONDS * 2:
            return {"symbol": symbol, "status": "NO_TRADE", "reason": "Market candle data is stale."}

        snapshot = {
            "symbol": symbol,
            "asset_class": asset_class,
            "timeframe": tf,
            "market_data_timestamp": now_dt.isoformat(),
            "closed_candle": {
                "open": ind_1m["open"],
                "high": ind_1m["high"],
                "low": ind_1m["low"],
                "close": ind_1m["close"],
                "volume": ind_1m["volume"],
            },
            "indicators_primary": ind_1m,
            "indicators_5m": {"ema_9": ind_5m["ema_9"], "ema_21": ind_5m["ema_21"], "ema_50": ind_5m["ema_50"], "rsi_14": ind_5m["rsi_14"]},
            "indicators_15m": {"ema_9": ind_15m["ema_9"], "ema_21": ind_15m["ema_21"], "ema_50": ind_15m["ema_50"], "rsi_14": ind_15m["rsi_14"]},
            "custom_instructions": (getattr(settings, "custom_ai_instructions", None) or "").strip(),
        }
        snapshot_hash = hashlib.sha256(
            json.dumps({"symbol": symbol, "tf": tf, "close_time": ind_1m["close_time"]}, sort_keys=True).encode()
        ).hexdigest()

        # Duplicate signal prevention for the same closed candle
        existing_consensus = (
            db.query(AIConsensus)
            .filter(AIConsensus.user_id == user.id, AIConsensus.snapshot_hash == snapshot_hash)
            .first()
        )
        if existing_consensus:
            return {"symbol": symbol, "status": "NO_TRADE", "reason": "Duplicate candle snapshot already evaluated."}

        mkt_ref = MarketDataReference(
            symbol=symbol,
            timeframe=tf,
            candle_open_time=datetime.fromtimestamp(ind_1m["open_time"] / 1000.0, tz=timezone.utc),
            candle_close_time=candle_close_dt,
            open_price=ind_1m["open"],
            high_price=ind_1m["high"],
            low_price=ind_1m["low"],
            close_price=ind_1m["close"],
            volume=ind_1m["volume"],
            indicators_json=ind_1m,
            snapshot_hash=snapshot_hash,
        )
        db.add(mkt_ref)
        db.flush()

        # Step 4 & 5: Load effective enabled AI providers (user's own or inherited from Admin)
        eff_providers = resolve_effective_ai_providers(db, user)
        enabled_keys = tuple(p.provider_key for p in eff_providers if p.enabled and p.encrypted_api_key)
        if not enabled_keys:
            return {"symbol": symbol, "status": "NO_TRADE", "reason": "No AI providers are enabled in AI Config."}

        providers_map = {}
        for p in eff_providers:
            if not p.enabled or not p.encrypted_api_key:
                continue
            providers_map[p.provider_key] = self.consensus_engine.build_provider(
                provider_key=p.provider_key,
                api_key=decrypt_secret(p.encrypted_api_key),
                model_name=p.model_name or "default",
                timeout_seconds=p.timeout_seconds or 15,
                max_retries=p.max_retries or 1,
                temperature=p.temperature if p.temperature is not None else 0.1,
            )

        # Step 6, 7, 8: Validate & check strict unanimous consensus across enabled AIs
        consensus = await self.consensus_engine.run_parallel_analysis(
            providers=providers_map,
            snapshot=snapshot,
            min_confidence=risk_cfg.min_confidence_threshold,
            max_stale_seconds=app_settings.MARKET_DATA_MAX_STALE_SECONDS,
            snapshot_timestamp=now_dt,
            enabled_providers=enabled_keys,
        )

        # Record individual AI analyses & update provider stats
        for p_key in REQUIRED_PROVIDERS:
            res = consensus.results.get(p_key)
            eff_p = next((x for x in eff_providers if x.provider_key == p_key), None)
            db_p = eff_p.db_provider if eff_p else None
            if res:
                if db_p:
                    db_p.total_calls += 1
                    db_p.last_latency_ms = res.response_time_ms
                    if res.status != "OK":
                        db_p.total_errors += 1
                        db_p.last_error = res.error_message
                out = res.output
                db.add(
                    AIAnalysis(
                        user_id=user.id,
                        market_data_ref_id=mkt_ref.id,
                        provider_key=p_key,
                        model_name=res.model_name,
                        symbol=symbol,
                        decision=out.decision if out else "NO_TRADE",
                        confidence=out.confidence if out else 0.0,
                        market_trend=out.market_trend if out else "SIDEWAYS",
                        technical_analysis=out.technical_analysis if out else "",
                        entry_price=out.entry_price if out else None,
                        suggested_stop_loss=out.suggested_stop_loss if out else None,
                        suggested_take_profit=out.suggested_take_profit if out else None,
                        risk_to_reward_ratio=out.risk_to_reward_ratio if out else None,
                        supporting_reasons=out.supporting_reasons if out else [],
                        reasons_to_avoid=out.reasons_to_avoid if out else [],
                        response_time_ms=res.response_time_ms,
                        status=res.status,
                        error_message=res.error_message,
                        market_data_timestamp=now_dt,
                    )
                )

        cons_row = AIConsensus(
            user_id=user.id,
            market_data_ref_id=mkt_ref.id,
            symbol=symbol,
            timeframe=tf,
            final_decision=consensus.final_decision,
            unanimous=consensus.unanimous,
            agreement_count=consensus.agreement_count,
            approved_for_risk=consensus.approved_for_risk,
            rejection_reason=consensus.rejection_reason,
            min_confidence_used=risk_cfg.min_confidence_threshold,
            snapshot_hash=snapshot_hash,
            gemini_decision=consensus.decisions_by_provider.get("gemini", "NO_TRADE"),
            deepseek_decision=consensus.decisions_by_provider.get("deepseek", "NO_TRADE"),
            openai_decision=consensus.decisions_by_provider.get("openai", "NO_TRADE"),
            anthropic_decision=consensus.decisions_by_provider.get("anthropic", "NO_TRADE"),
            meta_decision=consensus.decisions_by_provider.get("meta", "NO_TRADE"),
        )
        db.add(cons_row)
        db.flush()

        if not consensus.approved_for_risk:
            db.commit()
            return {"symbol": symbol, "status": "NO_TRADE", "reason": consensus.rejection_reason}

        await NotificationService.notify(
            db, user.id, "AI_UNANIMOUS", f"4/4 AI Consensus: {consensus.final_decision} {symbol}",
            f"All 4 AIs agreed on {consensus.final_decision} for {symbol}. Validating strategy & risk.",
        )

        # Step 9 & 10: Technical Strategy Engine validation
        strat_ver = db.query(StrategyVersion).filter(StrategyVersion.is_active.is_(True)).first()
        strat_engine = TechnicalStrategyEngine(strat_ver.config_json if strat_ver else {})

        open_pos_for_symbol = (
            db.query(Position)
            .filter(Position.user_id == user.id, Position.mode == settings.trading_mode, Position.symbol == symbol, Position.status == "OPEN")
            .first()
        )
        held_qty = open_pos_for_symbol.quantity if open_pos_for_symbol else 0.0

        if getattr(settings, "strategy_enabled", True):
            strat_res = strat_engine.validate(
                direction=consensus.final_decision,
                primary_ind=ind_1m,
                htf_5m_ind=ind_5m,
                htf_15m_ind=ind_15m,
                atr_sl_multiplier=risk_cfg.atr_stop_loss_multiplier,
                min_net_rr=risk_cfg.min_reward_to_risk,
                held_base_qty=held_qty,
            )
        else:
            from app.services.strategy.engine import StrategyValidationResult
            close_px = ind_1m["close"]
            atr_val = ind_1m["atr_14"] or (close_px * 0.0025)
            sl_d = max(atr_val * risk_cfg.atr_stop_loss_multiplier, close_px * 0.002)
            rr_tgt = max(risk_cfg.min_reward_to_risk, 1.5)
            if consensus.final_decision == "SELL":
                can_sell = held_qty > 0
                strat_res = StrategyValidationResult(
                    approved=can_sell,
                    direction="SELL" if can_sell else "NO_TRADE",
                    reason="AI-only mode (strategy filter OFF)." if can_sell else "SELL rejected: no Spot asset held.",
                    net_rr_ratio=rr_tgt,
                    stop_loss_price=round(close_px + sl_d, 6),
                    take_profit_price=round(close_px - sl_d * rr_tgt, 6),
                    checks={"strategy_bypassed": True, "holds_asset": can_sell},
                )
            else:
                strat_res = StrategyValidationResult(
                    approved=True,
                    direction="BUY",
                    reason="AI-only mode (strategy filter OFF).",
                    net_rr_ratio=rr_tgt,
                    stop_loss_price=round(close_px - sl_d, 6),
                    take_profit_price=round(close_px + sl_d * rr_tgt, 6),
                    checks={"strategy_bypassed": True},
                )

        sig_row = TradingSignal(
            user_id=user.id,
            consensus_id=cons_row.id,
            strategy_version_id=strat_ver.id if strat_ver else None,
            symbol=symbol,
            direction=consensus.final_decision,
            strategy_approved=strat_res.approved,
            risk_approved=False,
            rejection_reason=None if strat_res.approved else strat_res.reason,
            indicators_summary=ind_1m,
            net_rr_ratio=strat_res.net_rr_ratio,
        )
        db.add(sig_row)
        db.flush()

        if not strat_res.approved:
            db.commit()
            return {"symbol": symbol, "status": "NO_TRADE", "reason": strat_res.reason}

        # Step 11, 12, 13, 14: Independent Risk Engine + Balance/Filter/Duplicate check
        date_key = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        daily_stat = (
            db.query(DailyRiskStatistic)
            .filter(DailyRiskStatistic.user_id == user.id, DailyRiskStatistic.date_key == date_key, DailyRiskStatistic.mode == settings.trading_mode)
            .first()
        )
        open_positions = (
            db.query(Position)
            .filter(Position.user_id == user.id, Position.mode == settings.trading_mode, Position.status == "OPEN")
            .all()
        )
        cap_used_inr = sum(p.quantity * p.entry_price * settings.usdt_inr_rate for p in open_positions)

        if settings.trading_mode == "PAPER":
            paper_acct = db.query(PaperTradingRecord).filter(PaperTradingRecord.user_id == user.id).first()
            available_usdt = paper_acct.usdt_balance if paper_acct else 0.0
        else:
            live_client = self._get_binance_client(db, user.id, testnet=False)
            if not live_client:
                return {"symbol": symbol, "status": "NO_TRADE", "reason": "Live Binance connection not configured."}
            balances = await live_client.get_balances()
            usdt_bal = next((b for b in balances if b["asset"] == "USDT"), None)
            available_usdt = usdt_bal["free"] if usdt_bal else 0.0

        last_order = (
            db.query(Order)
            .filter(Order.user_id == user.id, Order.mode == settings.trading_mode)
            .order_by(Order.created_at.desc())
            .first()
        )
        secs_since = (now_dt - last_order.created_at.replace(tzinfo=timezone.utc)).total_seconds() if last_order else None

        if consensus.final_decision == "BUY":
            if open_pos_for_symbol:
                sig_row.rejection_reason = f"Duplicate position prevented: already OPEN in {symbol}."
                db.commit()
                return {"symbol": symbol, "status": "NO_TRADE", "reason": sig_row.rejection_reason}

            risk_res = self.risk_engine.evaluate_buy(
                risk_cfg=risk_cfg,
                symbol=symbol,
                entry_price=ind_1m["close"],
                stop_loss_price=strat_res.stop_loss_price,
                take_profit_price=strat_res.take_profit_price,
                usdt_inr_rate=settings.usdt_inr_rate,
                available_usdt=available_usdt,
                open_positions_count=len(open_positions),
                capital_currently_used_inr=cap_used_inr,
                trades_today=daily_stat.trades_count if daily_stat else 0,
                pair_trades_today=(daily_stat.pair_trades_json or {}).get(symbol, 0) if daily_stat else 0,
                daily_loss_inr=daily_stat.realised_loss_inr if daily_stat else 0.0,
                weekly_loss_inr=daily_stat.realised_loss_inr if daily_stat else 0.0,
                monthly_loss_inr=daily_stat.realised_loss_inr if daily_stat else 0.0,
                consecutive_losses=daily_stat.consecutive_losses if daily_stat else 0,
                seconds_since_last_trade=secs_since,
                symbol_filters=symbol_filters,
            )
            if not risk_res.approved:
                sig_row.rejection_reason = risk_res.reason
                db.commit()
                return {"symbol": symbol, "status": "NO_TRADE", "reason": risk_res.reason}

            sig_row.risk_approved = True
            db.commit()

            if not can_execute:
                return {
                    "symbol": symbol,
                    "status": "EVALUATED_ONLY",
                    "reason": f"4/4 BUY approved by Strategy & Risk, but execution skipped (bot is {settings.bot_status}).",
                }

            # Step 15, 16, 17: Execute order
            if settings.trading_mode == "PAPER":
                pos = self.paper_sim.execute_buy(
                    db=db,
                    user_id=user.id,
                    symbol=symbol,
                    quantity=risk_res.position_size_qty,
                    market_price=ind_1m["close"],
                    stop_loss=risk_res.stop_loss_price,
                    take_profit=risk_res.take_profit_price,
                    usdt_inr_rate=settings.usdt_inr_rate,
                    consensus_id=cons_row.id,
                )
                await NotificationService.notify(
                    db, user.id, "TRADE_EXECUTED", f"PAPER BUY Executed: {symbol}",
                    f"Bought {pos.quantity} {symbol} @ {pos.entry_price} | SL {pos.stop_loss_price} | TP {pos.take_profit_price}",
                )
                return {"symbol": symbol, "status": "EXECUTED_BUY", "position_id": pos.id}

            # LIVE execution with idempotency key & fill verification
            live_client = self._get_binance_client(db, user.id, testnet=False)
            cid = f"QT_BUY_{uuid.uuid4().hex[:16]}"
            resp = await live_client.place_spot_order(
                symbol=symbol, side="BUY", order_type="MARKET", quantity=risk_res.position_size_qty, client_order_id=cid
            )
            exec_qty = float(resp.get("executedQty", 0.0))
            cumm_quote = float(resp.get("cummulativeQuoteQty", 0.0))
            avg_price = (cumm_quote / exec_qty) if exec_qty > 0 else ind_1m["close"]
            fees_usdt = sum(float(f.get("commission", 0.0)) for f in resp.get("fills", []) if f.get("commissionAsset") == "USDT")
            order = Order(
                user_id=user.id,
                consensus_id=cons_row.id,
                mode="LIVE",
                symbol=symbol,
                side="BUY",
                order_type="MARKET",
                status=resp.get("status", "NEW"),
                client_order_id=cid,
                exchange_order_id=str(resp.get("orderId", "")),
                requested_qty=risk_res.position_size_qty,
                executed_qty=exec_qty,
                requested_price=ind_1m["close"],
                avg_fill_price=avg_price,
                stop_price=risk_res.stop_loss_price,
                take_profit_price=risk_res.take_profit_price,
                commission=fees_usdt,
                commission_asset="USDT",
                raw_response_json=resp,
            )
            db.add(order)
            db.flush()

            if exec_qty > 0:
                pos = Position(
                    user_id=user.id,
                    mode="LIVE",
                    symbol=symbol,
                    side="BUY",
                    status="OPEN",
                    quantity=exec_qty,
                    entry_price=avg_price,
                    current_price=avg_price,
                    stop_loss_price=risk_res.stop_loss_price,
                    take_profit_price=risk_res.take_profit_price,
                    consensus_id=cons_row.id,
                )
                db.add(pos)
                db.flush()
                order.position_id = pos.id
                await NotificationService.notify(
                    db, user.id, "TRADE_EXECUTED", f"LIVE BUY Executed: {symbol}",
                    f"Bought {exec_qty} {symbol} @ {avg_price} | SL {risk_res.stop_loss_price} | TP {risk_res.take_profit_price}",
                )
            db.commit()
            return {"symbol": symbol, "status": "LIVE_ORDER_SUBMITTED", "order_id": order.id}

        else:
            # SELL exit for existing open position
            if not open_pos_for_symbol:
                return {"symbol": symbol, "status": "NO_TRADE", "reason": "No open Spot position to SELL."}
            ok, reason = self.risk_engine.evaluate_sell(risk_cfg, open_pos_for_symbol.quantity, open_pos_for_symbol.quantity)
            if not ok:
                return {"symbol": symbol, "status": "NO_TRADE", "reason": reason}
            sig_row.risk_approved = True
            db.commit()
            if not can_execute:
                return {
                    "symbol": symbol,
                    "status": "EVALUATED_ONLY",
                    "reason": f"SELL approved by Strategy & Risk, but execution skipped (bot is {settings.bot_status}).",
                }
            if settings.trading_mode == "PAPER":
                trade = self.paper_sim.close_position(
                    db, open_pos_for_symbol, ind_1m["close"], settings.usdt_inr_rate,
                    reason="AI_UNANIMOUS_SELL", individual_decisions=consensus.decisions_by_provider,
                )
                return {"symbol": symbol, "status": "EXECUTED_SELL", "trade_id": trade.id}
            trade = await self._execute_live_sell(
                db, open_pos_for_symbol, ind_1m["close"], settings.usdt_inr_rate,
                reason="AI_UNANIMOUS_SELL", individual_decisions=consensus.decisions_by_provider,
            )
            return {"symbol": symbol, "status": "EXECUTED_SELL" if trade else "NO_TRADE", "trade_id": trade.id if trade else None}

    async def run_forever(self) -> None:
        settings = get_settings()
        while not self._stop:
            db = SessionLocal()
            try:
                users = db.query(User).filter(User.is_active.is_(True)).all()
                for user in users:
                    u_settings = db.query(UserSettings).filter(UserSettings.user_id == user.id).first()
                    r_cfg = db.query(RiskConfiguration).filter(RiskConfiguration.user_id == user.id).first()
                    if not u_settings or not r_cfg:
                        continue
                    await self.reconcile_open_orders_and_positions(db, user.id, u_settings.trading_mode)
                    await self.monitor_open_positions(db, user.id, u_settings, r_cfg)
                    if u_settings.bot_status == "RUNNING" and not u_settings.new_trades_blocked:
                        target_symbols = list(u_settings.supported_pairs or ["BTCUSDT", "ETHUSDT", "SOLUSDT"])
                        if getattr(u_settings, "auto_scan_all_market", False):
                            try:
                                top_cands = await MarketScannerService().scan_top_scalping_candidates(top_n=2)
                                if top_cands:
                                    target_symbols = [c["symbol"] for c in top_cands]
                            except Exception as scan_exc:
                                log_system(db, "WARNING", "market_scanner", f"Scanner fallback to configured pairs: {scan_exc}")
                        for sym in target_symbols:
                            await self.process_symbol_cycle(db, user, sym)

                wh = db.query(WorkerHealth).filter(WorkerHealth.worker_name == "primary_trading_worker").first()
                if wh:
                    wh.status = "HEALTHY"
                    wh.last_heartbeat = datetime.now(timezone.utc)
                    wh.db_ok = True
                    db.commit()
            except Exception as exc:
                log_system(db, "ERROR", "worker_loop", f"Worker cycle error: {exc}")
            finally:
                db.close()
            await asyncio.sleep(settings.WORKER_POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    worker = TradingWorkerEngine()
    asyncio.run(worker.run_forever())
