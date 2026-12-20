import uuid
from datetime import datetime, timezone
from typing import Dict, Optional
from sqlalchemy.orm import Session

from app.db.models import (
    DailyRiskStatistic,
    Order,
    OrderFill,
    PaperTradingRecord,
    PnLRecord,
    Position,
    Trade,
)


class PaperTradingSimulator:
    """Simulates realistic Binance Spot order execution, fees, slippage, and position lifecycle."""

    FEE_RATE = 0.001  # 0.10% Binance Spot standard fee
    SLIPPAGE_RATE = 0.0005  # 0.05% realistic market slippage

    @staticmethod
    def _today_key() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def execute_buy(
        self,
        db: Session,
        user_id: int,
        symbol: str,
        quantity: float,
        market_price: float,
        stop_loss: float,
        take_profit: float,
        usdt_inr_rate: float,
        consensus_id: Optional[int] = None,
        client_order_id: Optional[str] = None,
    ) -> Position:
        paper_acct = db.query(PaperTradingRecord).filter(PaperTradingRecord.user_id == user_id).first()
        if not paper_acct:
            raise ValueError("Paper trading account not initialized.")

        fill_price = round(market_price * (1.0 + self.SLIPPAGE_RATE), 6)
        notional_usdt = quantity * fill_price
        fee_usdt = round(notional_usdt * self.FEE_RATE, 6)
        total_cost = notional_usdt + fee_usdt

        if paper_acct.usdt_balance < total_cost:
            raise ValueError(f"Insufficient paper USDT balance ({paper_acct.usdt_balance:.2f} < {total_cost:.2f}).")

        cid = client_order_id or f"PAPER_BUY_{uuid.uuid4().hex[:16]}"
        order = Order(
            user_id=user_id,
            consensus_id=consensus_id,
            mode="PAPER",
            symbol=symbol,
            side="BUY",
            order_type="MARKET",
            status="FILLED",
            client_order_id=cid,
            exchange_order_id=f"SIM_{uuid.uuid4().hex[:10]}",
            requested_qty=quantity,
            executed_qty=quantity,
            requested_price=market_price,
            avg_fill_price=fill_price,
            stop_price=stop_loss,
            take_profit_price=take_profit,
            commission=fee_usdt,
            commission_asset="USDT",
            slippage_pct=self.SLIPPAGE_RATE * 100.0,
        )
        db.add(order)
        db.flush()

        db.add(
            OrderFill(
                order_id=order.id,
                exchange_trade_id=f"SIM_FILL_{uuid.uuid4().hex[:10]}",
                price=fill_price,
                qty=quantity,
                commission=fee_usdt,
                commission_asset="USDT",
            )
        )

        position = Position(
            user_id=user_id,
            mode="PAPER",
            symbol=symbol,
            side="BUY",
            status="OPEN",
            quantity=quantity,
            entry_price=fill_price,
            current_price=fill_price,
            stop_loss_price=stop_loss,
            take_profit_price=take_profit,
            consensus_id=consensus_id,
        )
        db.add(position)
        db.flush()

        order.position_id = position.id
        paper_acct.usdt_balance = round(paper_acct.usdt_balance - total_cost, 6)
        paper_acct.fees_paid_usdt = round(paper_acct.fees_paid_usdt + fee_usdt, 6)

        # Update daily stats
        date_key = self._today_key()
        stat = (
            db.query(DailyRiskStatistic)
            .filter(
                DailyRiskStatistic.user_id == user_id,
                DailyRiskStatistic.date_key == date_key,
                DailyRiskStatistic.mode == "PAPER",
            )
            .first()
        )
        if not stat:
            stat = DailyRiskStatistic(user_id=user_id, date_key=date_key, mode="PAPER", pair_trades_json={})
            db.add(stat)
            db.flush()

        stat.trades_count += 1
        pair_map = dict(stat.pair_trades_json or {})
        pair_map[symbol] = pair_map.get(symbol, 0) + 1
        stat.pair_trades_json = pair_map
        stat.capital_used_inr = round(stat.capital_used_inr + notional_usdt * usdt_inr_rate, 2)

        db.commit()
        db.refresh(position)
        return position

    def close_position(
        self,
        db: Session,
        position: Position,
        exit_market_price: float,
        usdt_inr_rate: float,
        reason: str = "SIGNAL_EXIT",
        individual_decisions: Optional[Dict[str, str]] = None,
    ) -> Trade:
        paper_acct = db.query(PaperTradingRecord).filter(PaperTradingRecord.user_id == position.user_id).first()
        fill_price = round(exit_market_price * (1.0 - self.SLIPPAGE_RATE), 6)
        notional_usdt = position.quantity * fill_price
        exit_fee_usdt = round(notional_usdt * self.FEE_RATE, 6)
        entry_fee_usdt = round((position.quantity * position.entry_price) * self.FEE_RATE, 6)
        total_fees_usdt = round(entry_fee_usdt + exit_fee_usdt, 6)

        gross_pnl_usdt = (fill_price - position.entry_price) * position.quantity
        net_pnl_usdt = gross_pnl_usdt - total_fees_usdt
        gross_pnl_inr = gross_pnl_usdt * usdt_inr_rate
        net_pnl_inr = net_pnl_usdt * usdt_inr_rate
        risk_dist = abs(position.entry_price - position.stop_loss_price)
        r_multiple = ((fill_price - position.entry_price) / risk_dist) if risk_dist > 0 else 0.0

        exit_order = Order(
            user_id=position.user_id,
            position_id=position.id,
            consensus_id=position.consensus_id,
            mode="PAPER",
            symbol=position.symbol,
            side="SELL",
            order_type="MARKET",
            status="FILLED",
            client_order_id=f"PAPER_SELL_{uuid.uuid4().hex[:16]}",
            exchange_order_id=f"SIM_{uuid.uuid4().hex[:10]}",
            requested_qty=position.quantity,
            executed_qty=position.quantity,
            requested_price=exit_market_price,
            avg_fill_price=fill_price,
            commission=exit_fee_usdt,
            commission_asset="USDT",
            slippage_pct=self.SLIPPAGE_RATE * 100.0,
        )
        db.add(exit_order)
        db.flush()

        db.add(
            OrderFill(
                order_id=exit_order.id,
                exchange_trade_id=f"SIM_FILL_{uuid.uuid4().hex[:10]}",
                price=fill_price,
                qty=position.quantity,
                commission=exit_fee_usdt,
                commission_asset="USDT",
            )
        )

        position.status = "CLOSED"
        position.current_price = fill_price
        position.unrealised_pnl_usdt = 0.0
        position.unrealised_pnl_inr = 0.0
        position.closed_at = datetime.now(timezone.utc)

        if paper_acct:
            paper_acct.usdt_balance = round(paper_acct.usdt_balance + notional_usdt - exit_fee_usdt, 6)
            paper_acct.realised_pnl_usdt = round(paper_acct.realised_pnl_usdt + net_pnl_usdt, 6)
            paper_acct.fees_paid_usdt = round(paper_acct.fees_paid_usdt + exit_fee_usdt, 6)

        trade = Trade(
            user_id=position.user_id,
            position_id=position.id,
            consensus_id=position.consensus_id,
            mode="PAPER",
            symbol=position.symbol,
            side="BUY",
            entry_price=position.entry_price,
            exit_price=fill_price,
            quantity=position.quantity,
            stop_loss=position.stop_loss_price,
            take_profit=position.take_profit_price,
            entry_time=position.opened_at,
            exit_time=position.closed_at,
            fees_usdt=total_fees_usdt,
            fees_inr=round(total_fees_usdt * usdt_inr_rate, 2),
            slippage_pct=self.SLIPPAGE_RATE * 100.0,
            gross_pnl_usdt=round(gross_pnl_usdt, 6),
            gross_pnl_inr=round(gross_pnl_inr, 2),
            net_pnl_usdt=round(net_pnl_usdt, 6),
            net_pnl_inr=round(net_pnl_inr, 2),
            r_multiple=round(r_multiple, 3),
            individual_decisions_json=individual_decisions or {},
            execution_status=reason,
        )
        db.add(trade)

        # Update DailyRiskStatistic & PnLRecord
        date_key = self._today_key()
        stat = (
            db.query(DailyRiskStatistic)
            .filter(
                DailyRiskStatistic.user_id == position.user_id,
                DailyRiskStatistic.date_key == date_key,
                DailyRiskStatistic.mode == "PAPER",
            )
            .first()
        )
        if stat:
            if net_pnl_inr < 0:
                stat.realised_loss_inr = round(stat.realised_loss_inr + abs(net_pnl_inr), 2)
                stat.consecutive_losses += 1
            else:
                stat.consecutive_losses = 0

        pnl_rec = (
            db.query(PnLRecord)
            .filter(
                PnLRecord.user_id == position.user_id,
                PnLRecord.mode == "PAPER",
                PnLRecord.period_type == "DAILY",
                PnLRecord.period_key == date_key,
            )
            .first()
        )
        if not pnl_rec:
            pnl_rec = PnLRecord(user_id=position.user_id, mode="PAPER", period_type="DAILY", period_key=date_key)
            db.add(pnl_rec)
            db.flush()

        pnl_rec.realised_pnl_usdt = round(pnl_rec.realised_pnl_usdt + net_pnl_usdt, 6)
        pnl_rec.realised_pnl_inr = round(pnl_rec.realised_pnl_inr + net_pnl_inr, 2)
        pnl_rec.fees_usdt = round(pnl_rec.fees_usdt + total_fees_usdt, 6)
        pnl_rec.trades_count += 1
        if net_pnl_usdt >= 0:
            pnl_rec.wins_count += 1
        else:
            pnl_rec.losses_count += 1

        db.commit()
        db.refresh(trade)
        return trade
