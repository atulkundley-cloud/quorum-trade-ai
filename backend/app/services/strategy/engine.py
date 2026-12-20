from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class StrategyValidationResult:
    approved: bool
    direction: str  # BUY | SELL | NO_TRADE
    reason: str
    net_rr_ratio: float
    stop_loss_price: float
    take_profit_price: float
    checks: Dict[str, bool]


class TechnicalStrategyEngine:
    """Validates unanimous AI signals against multi-timeframe technical indicators & Spot rules."""

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.cfg = config or {}

    def validate(
        self,
        direction: str,
        primary_ind: Dict[str, Any],
        htf_5m_ind: Optional[Dict[str, Any]],
        htf_15m_ind: Optional[Dict[str, Any]],
        atr_sl_multiplier: float = 1.5,
        min_net_rr: float = 1.5,
        estimated_fee_pct: float = 0.20,
        estimated_slippage_pct: float = 0.10,
        held_base_qty: float = 0.0,
    ) -> StrategyValidationResult:
        if direction not in ("BUY", "SELL"):
            return StrategyValidationResult(
                approved=False,
                direction="NO_TRADE",
                reason="Consensus direction is NO_TRADE.",
                net_rr_ratio=0.0,
                stop_loss_price=0.0,
                take_profit_price=0.0,
                checks={},
            )

        close = primary_ind["close"]
        atr = primary_ind["atr_14"]
        atr_pct = primary_ind["atr_pct"]
        min_atr_pct = float(self.cfg.get("min_atr_pct", 0.03))
        max_atr_pct = float(self.cfg.get("max_atr_pct", 3.5))
        min_vol_ratio = float(self.cfg.get("min_volume_ratio", 1.0))

        volatility_ok = min_atr_pct <= atr_pct <= max_atr_pct
        volume_ok = primary_ind["volume_ratio"] >= min_vol_ratio

        if direction == "BUY":
            ema_bull = primary_ind["ema_9"] > primary_ind["ema_21"]
            above_ema50 = close > primary_ind["ema_50"]
            rsi_min = float(self.cfg.get("rsi_bull_min", 45.0))
            rsi_max = float(self.cfg.get("rsi_bull_max", 72.0))
            rsi_ok = rsi_min <= primary_ind["rsi_14"] <= rsi_max
            macd_bull = primary_ind["macd_line"] > primary_ind["macd_signal"] and primary_ind["macd_hist"] > 0

            htf_5m_ok = True if htf_5m_ind is None else (htf_5m_ind["ema_9"] >= htf_5m_ind["ema_21"] and htf_5m_ind["close"] >= htf_5m_ind["ema_50"])
            htf_15m_ok = True if htf_15m_ind is None else (htf_15m_ind["ema_9"] >= htf_15m_ind["ema_21"])

            sl_dist = max(atr * atr_sl_multiplier, close * 0.002)
            sl_price = close - sl_dist
            # Target at least 2.0R gross so net R:R after fees+slippage clears 1.5
            gross_rr = max(min_net_rr + 0.3, 2.0)
            tp_price = close + (sl_dist * gross_rr)

            cost_pct = (estimated_fee_pct + estimated_slippage_pct) / 100.0
            net_reward = (tp_price - close) - (close * cost_pct)
            net_risk = (close - sl_price) + (close * cost_pct)
            net_rr = round(net_reward / net_risk, 3) if net_risk > 0 else 0.0
            rr_ok = net_rr >= min_net_rr

            checks = {
                "ema_9_above_21": ema_bull,
                "price_above_ema50": above_ema50,
                "rsi_bullish_range": rsi_ok,
                "macd_bullish": macd_bull,
                "volume_confirmed": volume_ok,
                "volatility_acceptable": volatility_ok,
                "htf_5m_confirmed": htf_5m_ok,
                "htf_15m_confirmed": htf_15m_ok,
                "net_rr_ok": rr_ok,
            }
            failed = [k for k, v in checks.items() if not v]
            if failed:
                return StrategyValidationResult(
                    approved=False,
                    direction="NO_TRADE",
                    reason=f"BUY rejected by strategy checks: {', '.join(failed)}",
                    net_rr_ratio=net_rr,
                    stop_loss_price=round(sl_price, 6),
                    take_profit_price=round(tp_price, 6),
                    checks=checks,
                )
            return StrategyValidationResult(
                approved=True,
                direction="BUY",
                reason="All primary and higher-timeframe BUY strategy checks passed.",
                net_rr_ratio=net_rr,
                stop_loss_price=round(sl_price, 6),
                take_profit_price=round(tp_price, 6),
                checks=checks,
            )

        # SELL validation (Spot only: must actually hold the asset!)
        holds_asset = held_base_qty > 0
        ema_bear = primary_ind["ema_9"] < primary_ind["ema_21"]
        rsi_bear_min = float(self.cfg.get("rsi_bear_min", 28.0))
        rsi_bear_max = float(self.cfg.get("rsi_bear_max", 55.0))
        rsi_ok = rsi_bear_min <= primary_ind["rsi_14"] <= rsi_bear_max
        macd_bear = primary_ind["macd_line"] < primary_ind["macd_signal"] and primary_ind["macd_hist"] < 0
        htf_5m_ok = True if htf_5m_ind is None else (htf_5m_ind["ema_9"] <= htf_5m_ind["ema_21"])

        sl_dist = max(atr * atr_sl_multiplier, close * 0.002)
        sl_price = close + sl_dist
        tp_price = max(close - (sl_dist * 2.0), close * 0.5)

        checks = {
            "holds_spot_asset": holds_asset,
            "ema_9_below_21": ema_bear,
            "rsi_bearish_range": rsi_ok,
            "macd_bearish": macd_bear,
            "htf_5m_confirmed": htf_5m_ok,
            "volatility_acceptable": volatility_ok,
        }
        failed = [k for k, v in checks.items() if not v]
        if failed:
            return StrategyValidationResult(
                approved=False,
                direction="NO_TRADE",
                reason=f"SELL rejected by strategy checks: {', '.join(failed)}",
                net_rr_ratio=0.0,
                stop_loss_price=round(sl_price, 6),
                take_profit_price=round(tp_price, 6),
                checks=checks,
            )
        return StrategyValidationResult(
            approved=True,
            direction="SELL",
            reason="Spot SELL exit validated with sufficient asset balance.",
            net_rr_ratio=1.5,
            stop_loss_price=round(sl_price, 6),
            take_profit_price=round(tp_price, 6),
            checks=checks,
        )
