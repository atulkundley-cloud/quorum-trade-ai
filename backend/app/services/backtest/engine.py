from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd

from app.services.strategy.engine import TechnicalStrategyEngine
from app.services.strategy.indicators import compute_indicators


class BacktestEngine:
    """
    Event-driven historical backtester with strict no-look-ahead bias:
    At bar i, indicators and strategy are computed ONLY on candles[0..i] (closed bars).
    Entries and exits execute on bar i+1 open (or bar i+1 high/low for SL/TP).
    """

    def run(
        self,
        candles: List[Dict[str, Any]],
        symbol: str,
        timeframe: str = "1m",
        initial_capital_inr: float = 10000.0,
        usdt_inr_rate: float = 85.0,
        risk_per_trade_pct: float = 0.5,
        max_alloc_pct: float = 35.0,
        fee_pct: float = 0.10,
        slippage_pct: float = 0.05,
        atr_sl_multiplier: float = 1.5,
        min_net_rr: float = 1.5,
        simulate_unanimous_ai: bool = True,
    ) -> Dict[str, Any]:
        if len(candles) < 70:
            raise ValueError("Need at least 70 historical candles to run a backtest.")

        df = pd.DataFrame(candles)
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = df[col].astype(float)

        strategy = TechnicalStrategyEngine()
        capital_inr = initial_capital_inr
        peak_capital_inr = initial_capital_inr
        max_drawdown_pct = 0.0
        total_fees_inr = 0.0

        open_pos: Optional[Dict[str, Any]] = None
        trades: List[Dict[str, Any]] = []
        equity_curve: List[Dict[str, Any]] = []

        fee_rate = fee_pct / 100.0
        slip_rate = slippage_pct / 100.0

        # Iterate bar by bar; never inspect df.iloc[i+1:] when making decisions at bar i
        for i in range(55, len(df) - 1):
            window = df.iloc[: i + 1]
            next_bar = df.iloc[i + 1]
            bar_time = datetime.fromtimestamp(int(df.iloc[i]["close_time"]) / 1000, tz=timezone.utc).isoformat()

            # Check SL / TP on next_bar if position is open
            if open_pos is not None:
                bar_low = float(next_bar["low"])
                bar_high = float(next_bar["high"])
                exit_price = None
                exit_reason = ""

                # Conservative assumption: check SL before TP if both hit in same candle
                if bar_low <= open_pos["stop_loss"]:
                    exit_price = open_pos["stop_loss"] * (1.0 - slip_rate)
                    exit_reason = "STOP_LOSS"
                elif bar_high >= open_pos["take_profit"]:
                    exit_price = open_pos["take_profit"] * (1.0 - slip_rate)
                    exit_reason = "TAKE_PROFIT"

                if exit_price is not None:
                    qty = open_pos["qty"]
                    gross_usdt = (exit_price - open_pos["entry_price"]) * qty
                    exit_fee_usdt = qty * exit_price * fee_rate
                    total_trade_fees_usdt = open_pos["entry_fee_usdt"] + exit_fee_usdt
                    net_usdt = gross_usdt - total_trade_fees_usdt
                    net_inr = net_usdt * usdt_inr_rate
                    fees_inr = total_trade_fees_usdt * usdt_inr_rate
                    total_fees_inr += fees_inr
                    capital_inr += net_inr

                    risk_dist = open_pos["entry_price"] - open_pos["stop_loss"]
                    r_mult = ((exit_price - open_pos["entry_price"]) / risk_dist) if risk_dist > 0 else 0.0

                    trades.append(
                        {
                            "symbol": symbol,
                            "entry_time": open_pos["entry_time"],
                            "exit_time": datetime.fromtimestamp(int(next_bar["close_time"]) / 1000, tz=timezone.utc).isoformat(),
                            "entry_price": round(open_pos["entry_price"], 6),
                            "exit_price": round(exit_price, 6),
                            "qty": qty,
                            "net_pnl_inr": round(net_inr, 2),
                            "fees_inr": round(fees_inr, 2),
                            "r_multiple": round(r_mult, 3),
                            "exit_reason": exit_reason,
                        }
                    )
                    open_pos = None

            peak_capital_inr = max(peak_capital_inr, capital_inr)
            dd = ((peak_capital_inr - capital_inr) / peak_capital_inr * 100.0) if peak_capital_inr > 0 else 0.0
            max_drawdown_pct = max(max_drawdown_pct, dd)
            equity_curve.append({"time": bar_time, "equity_inr": round(capital_inr, 2)})

            if open_pos is not None:
                continue

            # Compute indicators strictly on closed historical window [0..i]
            try:
                ind = compute_indicators(window)
            except ValueError:
                continue

            val = strategy.validate(
                direction="BUY",
                primary_ind=ind,
                htf_5m_ind=None,
                htf_15m_ind=None,
                atr_sl_multiplier=atr_sl_multiplier,
                min_net_rr=min_net_rr,
                estimated_fee_pct=fee_pct * 2,
                estimated_slippage_pct=slippage_pct * 2,
            )

            # In backtest mode, if simulate_unanimous_ai is True we treat confirmed technical setups as 4/4 AI aligned
            if val.approved and simulate_unanimous_ai:
                entry_price = float(next_bar["open"]) * (1.0 + slip_rate)
                sl_dist = entry_price - val.stop_loss_price
                if sl_dist <= 0:
                    continue

                risk_inr = capital_inr * (risk_per_trade_pct / 100.0)
                risk_usdt = risk_inr / usdt_inr_rate
                raw_qty = risk_usdt / sl_dist
                max_alloc_usdt = (capital_inr * (max_alloc_pct / 100.0)) / usdt_inr_rate
                qty = round(min(raw_qty, max_alloc_usdt / entry_price), 6)
                if qty <= 0 or (qty * entry_price) < 5.0:
                    continue

                entry_fee_usdt = qty * entry_price * fee_rate
                open_pos = {
                    "entry_price": entry_price,
                    "qty": qty,
                    "stop_loss": val.stop_loss_price,
                    "take_profit": val.take_profit_price,
                    "entry_fee_usdt": entry_fee_usdt,
                    "entry_time": datetime.fromtimestamp(int(next_bar["open_time"]) / 1000, tz=timezone.utc).isoformat(),
                }

        wins = [t for t in trades if t["net_pnl_inr"] > 0]
        losses = [t for t in trades if t["net_pnl_inr"] <= 0]
        gross_profit = sum(t["net_pnl_inr"] for t in wins)
        gross_loss = abs(sum(t["net_pnl_inr"] for t in losses))
        profit_factor = round(gross_profit / gross_loss, 3) if gross_loss > 0 else (round(gross_profit, 3) if gross_profit > 0 else 0.0)
        win_rate = round((len(wins) / len(trades) * 100.0), 2) if trades else 0.0
        avg_r = round(sum(t["r_multiple"] for t in trades) / len(trades), 3) if trades else 0.0

        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "start_time": datetime.fromtimestamp(int(df.iloc[0]["open_time"]) / 1000, tz=timezone.utc),
            "end_time": datetime.fromtimestamp(int(df.iloc[-1]["close_time"]) / 1000, tz=timezone.utc),
            "initial_capital_inr": round(initial_capital_inr, 2),
            "final_capital_inr": round(capital_inr, 2),
            "net_pnl_inr": round(capital_inr - initial_capital_inr, 2),
            "total_trades": len(trades),
            "winning_trades": len(wins),
            "losing_trades": len(losses),
            "win_rate": win_rate,
            "max_drawdown_pct": round(max_drawdown_pct, 2),
            "profit_factor": profit_factor,
            "avg_r_multiple": avg_r,
            "total_fees_inr": round(total_fees_inr, 2),
            "trades": trades,
            "equity_curve": equity_curve,
        }
