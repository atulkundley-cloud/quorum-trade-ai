from dataclasses import dataclass
from typing import Dict, Optional

from app.db.models import RiskConfiguration
from app.services.binance.client import SymbolFilters


@dataclass
class RiskApprovalResult:
    approved: bool
    reason: str
    position_size_qty: float
    position_notional_usdt: float
    position_notional_inr: float
    risk_amount_inr: float
    stop_loss_price: float
    take_profit_price: float


class IndependentRiskEngine:
    """
    Independent Risk Management Engine.
    Never allows AI models to bypass capital, loss, or position limits.
    """

    def evaluate_buy(
        self,
        risk_cfg: RiskConfiguration,
        symbol: str,
        entry_price: float,
        stop_loss_price: float,
        take_profit_price: float,
        usdt_inr_rate: float,
        available_usdt: float,
        open_positions_count: int,
        capital_currently_used_inr: float,
        trades_today: int,
        pair_trades_today: int,
        daily_loss_inr: float,
        weekly_loss_inr: float,
        monthly_loss_inr: float,
        consecutive_losses: int,
        seconds_since_last_trade: Optional[float],
        symbol_filters: Optional[SymbolFilters] = None,
    ) -> RiskApprovalResult:
        def reject(msg: str) -> RiskApprovalResult:
            return RiskApprovalResult(
                approved=False,
                reason=msg,
                position_size_qty=0.0,
                position_notional_usdt=0.0,
                position_notional_inr=0.0,
                risk_amount_inr=0.0,
                stop_loss_price=stop_loss_price,
                take_profit_price=take_profit_price,
            )

        if risk_cfg.emergency_stop_active:
            return reject("Emergency stop is active.")

        if usdt_inr_rate <= 0:
            return reject("Invalid USDT/INR conversion rate.")

        capital_inr = risk_cfg.trading_capital_inr
        if capital_inr <= 0:
            return reject("Trading capital must be positive.")

        # 1. Loss limits (Daily, Weekly, Monthly, Consecutive)
        max_daily_loss_inr = capital_inr * (risk_cfg.max_daily_loss_pct / 100.0)
        if daily_loss_inr >= max_daily_loss_inr:
            return reject(f"Daily loss limit reached (₹{daily_loss_inr:.2f} >= ₹{max_daily_loss_inr:.2f}).")

        max_weekly_loss_inr = capital_inr * (risk_cfg.max_weekly_loss_pct / 100.0)
        if weekly_loss_inr >= max_weekly_loss_inr:
            return reject(f"Weekly loss limit reached (₹{weekly_loss_inr:.2f} >= ₹{max_weekly_loss_inr:.2f}).")

        max_monthly_loss_inr = capital_inr * (risk_cfg.max_monthly_loss_pct / 100.0)
        if monthly_loss_inr >= max_monthly_loss_inr:
            return reject(f"Monthly loss limit reached (₹{monthly_loss_inr:.2f} >= ₹{max_monthly_loss_inr:.2f}).")

        if consecutive_losses >= risk_cfg.max_consecutive_losses:
            return reject(f"Max consecutive losses reached ({consecutive_losses}/{risk_cfg.max_consecutive_losses}).")

        # 2. Trade count & concurrency limits
        if trades_today >= risk_cfg.max_trades_per_day:
            return reject(f"Max daily trades reached ({trades_today}/{risk_cfg.max_trades_per_day}).")

        if pair_trades_today >= risk_cfg.max_trades_per_pair:
            return reject(f"Max daily trades for {symbol} reached ({pair_trades_today}/{risk_cfg.max_trades_per_pair}).")

        if open_positions_count >= risk_cfg.max_open_positions:
            return reject(f"Max concurrent open positions reached ({open_positions_count}/{risk_cfg.max_open_positions}).")

        if (
            seconds_since_last_trade is not None
            and seconds_since_last_trade < risk_cfg.min_time_between_trades_sec
        ):
            return reject(
                f"Cooldown active ({int(seconds_since_last_trade)}s < {risk_cfg.min_time_between_trades_sec}s)."
            )

        # 3. Stop-loss & R:R sanity
        sl_distance = entry_price - stop_loss_price
        if sl_distance <= 0:
            return reject("Invalid stop-loss: must be below entry price for Spot BUY.")

        reward_distance = take_profit_price - entry_price
        rr = reward_distance / sl_distance if sl_distance > 0 else 0.0
        if rr < risk_cfg.min_reward_to_risk:
            return reject(f"Reward-to-risk {rr:.2f} below minimum {risk_cfg.min_reward_to_risk:.2f}.")

        # 4. Capital utilisation & reserve check
        max_deploy_inr = capital_inr * (risk_cfg.max_capital_utilisation_pct / 100.0)
        remaining_deployable_inr = max_deploy_inr - capital_currently_used_inr
        if remaining_deployable_inr <= 0:
            return reject(
                f"Capital utilisation limit ({risk_cfg.max_capital_utilisation_pct}%) reached."
            )

        # 5. Position size from actual stop-loss distance and allowed monetary risk
        allowed_risk_inr = capital_inr * (risk_cfg.max_loss_per_trade_pct / 100.0)
        allowed_risk_usdt = allowed_risk_inr / usdt_inr_rate

        raw_qty = allowed_risk_usdt / sl_distance

        # Cap by max allocation per trade and remaining deployable capital and available USDT
        max_alloc_inr = min(
            capital_inr * (risk_cfg.max_allocation_per_trade_pct / 100.0),
            remaining_deployable_inr,
            available_usdt * usdt_inr_rate,
        )
        max_alloc_usdt = max_alloc_inr / usdt_inr_rate
        if entry_price <= 0 or max_alloc_usdt <= 0:
            return reject("Insufficient available USDT balance or deployable capital.")

        capped_qty = min(raw_qty, max_alloc_usdt / entry_price)

        if symbol_filters is not None:
            qty = symbol_filters.round_quantity(capped_qty)
            sl_price_rounded = symbol_filters.round_price(stop_loss_price)
            tp_price_rounded = symbol_filters.round_price(take_profit_price)
            valid, filter_err = symbol_filters.validate_order(qty, entry_price)
            if not valid:
                return reject(f"Exchange filter rejected trade: {filter_err}")
            # Ensure exchange min_notional doesn't force risk above configured limit
            actual_risk_inr = qty * (entry_price - sl_price_rounded) * usdt_inr_rate
            if actual_risk_inr > allowed_risk_inr * 1.10:
                return reject(
                    f"Risk at rounded lot size (₹{actual_risk_inr:.2f}) exceeds max risk per trade (₹{allowed_risk_inr:.2f})."
                )
            stop_loss_price = sl_price_rounded
            take_profit_price = tp_price_rounded
        else:
            qty = round(capped_qty, 6)
            if qty <= 0:
                return reject("Calculated position size is zero.")

        notional_usdt = qty * entry_price
        notional_inr = notional_usdt * usdt_inr_rate
        actual_risk_inr = qty * (entry_price - stop_loss_price) * usdt_inr_rate

        return RiskApprovalResult(
            approved=True,
            reason="Risk checks passed.",
            position_size_qty=qty,
            position_notional_usdt=round(notional_usdt, 4),
            position_notional_inr=round(notional_inr, 2),
            risk_amount_inr=round(actual_risk_inr, 2),
            stop_loss_price=stop_loss_price,
            take_profit_price=take_profit_price,
        )

    def evaluate_sell(
        self,
        risk_cfg: RiskConfiguration,
        held_base_qty: float,
        requested_qty: float,
    ) -> tuple[bool, str]:
        if held_base_qty <= 0 or requested_qty <= 0:
            return False, "No Spot asset balance held to sell."
        if requested_qty > held_base_qty * 1.0001:
            return False, f"Requested sell qty {requested_qty} exceeds held Spot balance {held_base_qty}."
        return True, "Spot SELL risk checks passed."
