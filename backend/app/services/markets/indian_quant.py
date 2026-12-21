import asyncio
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
import httpx
import numpy as np
import pandas as pd

from app.services.strategy.indicators import candles_to_dataframe, compute_indicators

IST = timezone(timedelta(hours=5, minutes=30))

DEFAULT_SCORING_WEIGHTS: Dict[str, int] = {
    "price_action_trend": 20,
    "option_chain_oi": 20,
    "momentum_volume": 15,
    "options_greeks_iv": 10,
    "multi_timeframe": 10,
    "global_sentiment": 5,
    "institutional_positioning": 5,
    "liquidity_execution": 10,
    "news_event_risk": 5,
}

# Known recurring / major event risk dates (YYYY-MM-DD); extensible via config
MAJOR_EVENT_DATES: Dict[str, str] = {
    "2026-02-01": "Union Budget India",
}


def classify_market_stage(now_ist: Optional[datetime] = None) -> Dict[str, Any]:
    """Classify current IST time into one of the 6 time-based analysis stages."""
    now = now_ist or datetime.now(IST)
    wd = now.weekday()  # 0=Mon..6=Sun
    hhmm = now.hour * 100 + now.minute

    if wd >= 5:
        return {
            "stage": "STAGE_2_OVERNIGHT",
            "label": "Weekend / Overnight Outlook",
            "live_entries_allowed": False,
            "is_expiry_window": False,
        }
    if hhmm < 900:
        return {
            "stage": "STAGE_2_OVERNIGHT",
            "label": "Overnight Global & Macro Analysis",
            "live_entries_allowed": False,
            "is_expiry_window": False,
        }
    if 900 <= hhmm < 915:
        return {
            "stage": "STAGE_3_PRE_OPENING",
            "label": "Pre-Opening Session (Watchlist Only)",
            "live_entries_allowed": False,
            "is_expiry_window": False,
        }
    if 915 <= hhmm < 945:
        return {
            "stage": "STAGE_4_OPENING",
            "label": "Opening Range & Fake-Breakout Guard",
            "live_entries_allowed": True,
            "is_expiry_window": wd in (1, 3),
        }
    if 945 <= hhmm < 1445:
        return {
            "stage": "STAGE_5_LIVE_INTRADAY",
            "label": "Live Intraday Continuous Monitoring",
            "live_entries_allowed": True,
            "is_expiry_window": wd in (1, 3),
        }
    if 1445 <= hhmm <= 1530:
        return {
            "stage": "STAGE_6_BEFORE_CLOSING",
            "label": "Pre-Closing Momentum & Decay Check",
            "live_entries_allowed": True,
            "is_expiry_window": wd in (1, 3),
        }
    return {
        "stage": "STAGE_1_PREVIOUS_CLOSING",
        "label": "Post-Close Session Review & Next-Day Prep",
        "live_entries_allowed": False,
        "is_expiry_window": False,
    }


def analyze_previous_session(daily_candles: List[Dict[str, Any]], intraday_candles: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Section 1A: Complete previous trading session analysis."""
    if not daily_candles or len(daily_candles) < 2:
        return {"data_status": "DATA UNAVAILABLE", "summary": "Insufficient daily candles for previous session analysis."}

    prev_day = daily_candles[-2]
    prior_day = daily_candles[-3] if len(daily_candles) >= 3 else prev_day
    o, h, l, c = float(prev_day["open"]), float(prev_day["high"]), float(prev_day["low"]), float(prev_day["close"])
    prev_c = float(prior_day["close"])
    rng = max(h - l, 0.01)
    points_chg = round(c - prev_c, 2)
    pct_chg = round((points_chg / prev_c) * 100.0, 2) if prev_c > 0 else 0.0
    gap_pts = round(o - prev_c, 2)
    gap_type = "GAP_UP" if gap_pts > prev_c * 0.002 else ("GAP_DOWN" if gap_pts < -prev_c * 0.002 else "FLAT_OPEN")
    closing_strength = round((c - l) / rng, 2)  # 0=closed at low, 1=closed at high

    if closing_strength >= 0.7:
        close_pos = "NEAR_HIGH"
        control = "BUYERS_IN_CONTROL"
    elif closing_strength <= 0.3:
        close_pos = "NEAR_LOW"
        control = "SELLERS_IN_CONTROL"
    else:
        close_pos = "MIDDLE"
        control = "BALANCED"

    trend = "BULLISH" if c > o and closing_strength > 0.55 else ("BEARISH" if c < o and closing_strength < 0.45 else "SIDEWAYS")
    structure = "TRENDING" if abs(c - o) / rng >= 0.55 else "RANGE_BOUND"

    # Failed breakout / breakdown detection against prior day high/low
    failed_breakout = h > float(prior_day["high"]) and c < float(prior_day["high"])
    failed_breakdown = l < float(prior_day["low"]) and c > float(prior_day["low"])

    first_hr_move = 0.0
    last_hr_move = 0.0
    if intraday_candles and len(intraday_candles) >= 24:
        first_hr_move = round(float(intraday_candles[min(11, len(intraday_candles) - 1)]["close"]) - float(intraday_candles[0]["open"]), 2)
        last_hr_move = round(float(intraday_candles[-1]["close"]) - float(intraday_candles[-min(12, len(intraday_candles))]["open"]), 2)

    return {
        "data_status": "LIVE",
        "open": o,
        "high": h,
        "low": l,
        "close": c,
        "previous_close": prev_c,
        "points_change": points_chg,
        "pct_change": pct_chg,
        "gap_points": gap_pts,
        "gap_type": gap_type,
        "intraday_trend": trend,
        "structure": structure,
        "closing_strength": closing_strength,
        "close_position": close_pos,
        "control": control,
        "first_hour_move": first_hr_move,
        "last_hour_move": last_hr_move,
        "session_range_pts": round(rng, 2),
        "failed_breakout": failed_breakout,
        "failed_breakdown": failed_breakdown,
        "key_levels": {
            "pdh": h,
            "pdl": l,
            "pdc": c,
            "pivot": round((h + l + c) / 3.0, 2),
        },
        "next_session_outlook": {
            "bullish_scenario": f"Sustained hold above PDH ({h}) or Pivot ({round((h + l + c) / 3.0, 2)}) favors CE continuation.",
            "bearish_scenario": f"Rejection below PDL ({l}) favors PE momentum.",
            "sideways_scenario": f"Consolidation between {l} and {h} implies range-bound decay risk.",
        },
    }


def _compute_supertrend(df: pd.DataFrame, period: int = 10, mult: float = 3.0) -> Tuple[str, float]:
    if len(df) < period + 2:
        return "NEUTRAL", float(df["close"].iloc[-1])
    high = df["high"].values
    low = df["low"].values
    close = df["close"].values
    tr = np.maximum(high[1:] - low[1:], np.maximum(np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])))
    atr = pd.Series(tr).rolling(period).mean().bfill().values
    hl2 = (high[1:] + low[1:]) / 2.0
    upper = hl2 + mult * atr
    lower = hl2 - mult * atr
    direction = 1
    st_val = lower[-1]
    for i in range(1, len(close) - 1):
        if close[i + 1] > upper[i]:
            direction = 1
        elif close[i + 1] < lower[i]:
            direction = -1
        st_val = lower[i] if direction == 1 else upper[i]
    return ("BULLISH" if direction == 1 else "BEARISH"), round(float(st_val), 2)


def _compute_adx(df: pd.DataFrame, period: int = 14) -> float:
    if len(df) < period * 2:
        return 18.0
    high = df["high"]
    low = df["low"]
    close = df["close"]
    plus_dm = high.diff().clip(lower=0.0)
    minus_dm = (-low.diff()).clip(lower=0.0)
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    atr = tr.rolling(period).mean().replace(0, np.nan)
    plus_di = 100.0 * (plus_dm.rolling(period).mean() / atr)
    minus_di = 100.0 * (minus_dm.rolling(period).mean() / atr)
    dx = (100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)).fillna(0.0)
    adx = float(dx.rolling(period).mean().iloc[-1])
    return round(0.0 if math.isnan(adx) else adx, 2)


def compute_tf_snapshot(candles: List[Dict[str, Any]], label: str) -> Dict[str, Any]:
    """Compute full technical snapshot for a single timeframe without lookahead bias."""
    if not candles or len(candles) < 25:
        return {"timeframe": label, "data_status": "DATA UNAVAILABLE"}

    df = candles_to_dataframe(candles, closed_only=True)
    if len(df) < 20:
        return {"timeframe": label, "data_status": "DATA UNAVAILABLE"}

    base = compute_indicators(df) if len(df) >= 55 else {
        "open": float(df["open"].iloc[-1]),
        "high": float(df["high"].iloc[-1]),
        "low": float(df["low"].iloc[-1]),
        "close": float(df["close"].iloc[-1]),
        "volume": float(df["volume"].iloc[-1]),
        "ema_9": round(float(df["close"].ewm(span=9, adjust=False).mean().iloc[-1]), 2),
        "ema_21": round(float(df["close"].ewm(span=21, adjust=False).mean().iloc[-1]), 2),
        "ema_50": round(float(df["close"].ewm(span=min(50, len(df)), adjust=False).mean().iloc[-1]), 2),
        "rsi_14": 50.0,
        "macd_line": 0.0,
        "macd_signal": 0.0,
        "macd_hist": 0.0,
        "atr_14": round(float((df["high"] - df["low"]).tail(14).mean()), 2),
        "volume_ratio": 1.0,
        "support": round(float(df["low"].tail(20).min()), 2),
        "resistance": round(float(df["high"].tail(20).max()), 2),
    }

    close = df["close"]
    ema_20 = round(float(close.ewm(span=20, adjust=False).mean().iloc[-1]), 2)
    ema_200 = round(float(close.ewm(span=min(200, len(close)), adjust=False).mean().iloc[-1]), 2)
    st_dir, st_val = _compute_supertrend(df)
    adx = _compute_adx(df)

    sma_20 = close.rolling(20).mean().iloc[-1]
    std_20 = close.rolling(20).std().iloc[-1]
    bb_upper = round(float(sma_20 + 2 * std_20), 2) if not pd.isna(sma_20) else base["close"]
    bb_lower = round(float(sma_20 - 2 * std_20), 2) if not pd.isna(sma_20) else base["close"]

    typical = (df["high"] + df["low"] + df["close"]) / 3.0
    vol_sum = float(df["volume"].sum())
    vwap = round(float((typical * df["volume"]).sum() / vol_sum), 2) if vol_sum > 0 else base["close"]

    # Fibonacci levels from recent swing
    swing_h = float(df["high"].tail(50).max())
    swing_l = float(df["low"].tail(50).min())
    diff = max(swing_h - swing_l, 0.01)
    fib = {
        "0.382": round(swing_h - 0.382 * diff, 2),
        "0.500": round(swing_h - 0.5 * diff, 2),
        "0.618": round(swing_h - 0.618 * diff, 2),
    }

    # Simple Volume Profile POC (modal price bucket)
    poc = base["close"]
    try:
        bins = pd.cut(df["close"], bins=10)
        poc_bin = df.groupby(bins, observed=False)["volume"].sum().idxmax()
        poc = round(float((poc_bin.left + poc_bin.right) / 2.0), 2)
    except Exception:
        pass

    # Divergence check (last 15 bars price vs RSI direction)
    rsi_div = "NONE"
    if len(df) >= 20:
        p_now, p_prev = float(close.iloc[-1]), float(close.iloc[-10])
        if p_now < p_prev and base["rsi_14"] > 42 and base["macd_hist"] > -abs(base["close"] * 0.0005):
            rsi_div = "POTENTIAL_BULLISH_DIVERGENCE"
        elif p_now > p_prev and base["rsi_14"] < 58 and base["macd_hist"] < abs(base["close"] * 0.0005):
            rsi_div = "POTENTIAL_BEARISH_DIVERGENCE"

    bull_aligned = base["ema_9"] > ema_20 > base["ema_50"] and base["close"] > vwap
    bear_aligned = base["ema_9"] < ema_20 < base["ema_50"] and base["close"] < vwap
    trend = "BULLISH" if bull_aligned else ("BEARISH" if bear_aligned else "NEUTRAL")

    return {
        "timeframe": label,
        "data_status": "LIVE",
        **base,
        "ema_20": ema_20,
        "ema_200": ema_200,
        "vwap": vwap,
        "supertrend_dir": st_dir,
        "supertrend_val": st_val,
        "adx_14": adx,
        "bb_upper": bb_upper,
        "bb_lower": bb_lower,
        "fibonacci": fib,
        "volume_profile_poc": poc,
        "divergence": rsi_div,
        "trend": trend,
    }


def deep_analyze_option_chain(oc: Dict[str, Any], spot: float, spot_change_pct: float) -> Dict[str, Any]:
    """Section 1C & 1D: Deep Option Chain, OI buildup/unwinding, Greeks & best contract selection."""
    if not oc or oc.get("status") != "LIVE" or not oc.get("rows"):
        return {
            "data_status": "DATA UNAVAILABLE",
            "score_oi": 0,
            "score_greeks": 0,
            "score_liquidity": 0,
            "pcr": None,
            "max_pain": None,
            "interpretation": oc.get("message") or "Option chain data unavailable.",
            "best_ce_contract": None,
            "best_pe_contract": None,
        }

    rows = oc["rows"]
    total_ce_oi = sum(int(r.get("ce_oi") or 0) for r in rows)
    total_pe_oi = sum(int(r.get("pe_oi") or 0) for r in rows)
    total_ce_chg_oi = sum(int(r.get("ce_chg_oi") or 0) for r in rows)
    total_pe_chg_oi = sum(int(r.get("pe_chg_oi") or 0) for r in rows)
    pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 0.0

    # Max Pain approximation over visible strikes
    best_mp_strike = oc.get("atm_strike") or spot
    min_pain = float("inf")
    for candidate in rows:
        k = float(candidate["strike"])
        pain = sum(max(0.0, k - float(r["strike"])) * int(r.get("ce_oi") or 0) + max(0.0, float(r["strike"]) - k) * int(r.get("pe_oi") or 0) for r in rows)
        if pain < min_pain:
            min_pain = pain
            best_mp_strike = k

    # Classify OI + Price + Premium behaviour (Writing vs Covering vs Unwinding)
    if spot_change_pct > 0.15 and total_ce_chg_oi < 0 and total_pe_chg_oi > 0:
        oi_regime = "SHORT_COVERING_AND_PUT_WRITING"
        oi_bias = "BULLISH"
    elif spot_change_pct < -0.15 and total_pe_chg_oi < 0 and total_ce_chg_oi > 0:
        oi_regime = "LONG_UNWINDING_AND_CALL_WRITING"
        oi_bias = "BEARISH"
    elif total_pe_chg_oi > total_ce_chg_oi * 1.25:
        oi_regime = "PUT_WRITING_SUPPORT"
        oi_bias = "BULLISH"
    elif total_ce_chg_oi > total_pe_chg_oi * 1.25:
        oi_regime = "CALL_WRITING_RESISTANCE"
        oi_bias = "BEARISH"
    else:
        oi_regime = "BALANCED_OI"
        oi_bias = "NEUTRAL"

    # Contract selection (evaluate ATM & +/- 2 strikes for Delta 0.35-0.60, spread < 2%, volume & OI)
    def _pick_best(opt_type: str) -> Optional[Dict[str, Any]]:
        best = None
        best_rank = -1.0
        for r in rows:
            ltp = float(r.get(f"{opt_type.lower()}_ltp") or 0.0)
            oi = int(r.get(f"{opt_type.lower()}_oi") or 0)
            vol = int(r.get(f"{opt_type.lower()}_vol") or 0)
            bid = float(r.get(f"{opt_type.lower()}_bid") or 0.0)
            ask = float(r.get(f"{opt_type.lower()}_ask") or 0.0)
            iv = float(r.get(f"{opt_type.lower()}_iv") or 0.0)
            greeks = r.get(f"{opt_type.lower()}_greeks") or {}
            delta = abs(float(greeks.get("delta") or 0.0))
            if ltp <= 5.0 or oi <= 0 or vol <= 0:
                continue
            spread_pct = ((ask - bid) / ltp * 100.0) if (ask > bid > 0 and ltp > 0) else 0.5
            if delta < 0.25 or delta > 0.72:
                continue
            liq_score = min(10.0, (math.log10(max(10, vol)) * 1.2) + (math.log10(max(10, oi)) * 0.8) - spread_pct)
            delta_fit = 10.0 - abs(delta - 0.48) * 15.0
            rank = liq_score + delta_fit
            if rank > best_rank:
                best_rank = rank
                best = {
                    "strike": r["strike"],
                    "option_type": opt_type,
                    "ltp": ltp,
                    "iv": iv,
                    "greeks": greeks,
                    "oi": oi,
                    "volume": vol,
                    "bid": bid,
                    "ask": ask,
                    "spread_pct": round(spread_pct, 2),
                    "liquidity_score": round(max(0.0, min(10.0, liq_score)), 1),
                }
        return best

    best_ce = _pick_best("CE")
    best_pe = _pick_best("PE")

    return {
        "data_status": "LIVE",
        "pcr": pcr,
        "max_pain": best_mp_strike,
        "total_ce_oi": total_ce_oi,
        "total_pe_oi": total_pe_oi,
        "total_ce_chg_oi": total_ce_chg_oi,
        "total_pe_chg_oi": total_pe_chg_oi,
        "oi_regime": oi_regime,
        "oi_bias": oi_bias,
        "highest_call_oi": oc.get("highest_call_oi"),
        "highest_put_oi": oc.get("highest_put_oi"),
        "best_ce_contract": best_ce,
        "best_pe_contract": best_pe,
        "interpretation": f"PCR={pcr}, MaxPain={best_mp_strike}, Regime={oi_regime}",
    }


async def fetch_global_macro_context() -> Dict[str, Any]:
    """Section 1E: Global indices, US futures, USD/INR, Crude, Gold."""
    symbols = {
        "dow_jones": "^DJI",
        "nasdaq": "^IXIC",
        "sp500": "^GSPC",
        "nikkei": "^N225",
        "hang_seng": "^HSI",
        "us_futures_es": "ES=F",
        "usd_inr": "INR=X",
        "crude_oil": "CL=F",
        "gold": "GC=F",
    }

    async def _one(key: str, sym: str) -> Tuple[str, Optional[Dict[str, Any]]]:
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(url, params={"interval": "1d", "range": "5d"}, headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code >= 400:
                    return key, None
                res = (r.json().get("chart") or {}).get("result") or []
                if not res:
                    return key, None
                meta = res[0].get("meta") or {}
                px = float(meta.get("regularMarketPrice") or 0.0)
                prev = float(meta.get("chartPreviousClose") or meta.get("previousClose") or px or 1.0)
                pct = round(((px - prev) / prev) * 100.0, 2) if prev > 0 else 0.0
                return key, {"price": round(px, 2), "change_pct": pct}
        except Exception:
            return key, None

    pairs = await asyncio.gather(*[_one(k, s) for k, s in symbols.items()])
    data = {k: v for k, v in pairs}
    eq_changes = [data[k]["change_pct"] for k in ("dow_jones", "nasdaq", "sp500", "us_futures_es") if data.get(k)]
    avg_eq = sum(eq_changes) / len(eq_changes) if eq_changes else 0.0
    sentiment = "BULLISH" if avg_eq > 0.35 else ("BEARISH" if avg_eq < -0.35 else "NEUTRAL")
    available_count = sum(1 for v in data.values() if v is not None)
    return {
        "data_status": "LIVE" if available_count >= 3 else "DATA UNAVAILABLE",
        "sentiment": sentiment,
        "avg_us_equity_pct": round(avg_eq, 2),
        "instruments": data,
    }


async def fetch_fii_dii_context() -> Dict[str, Any]:
    """Section 1F: FII / DII institutional cash activity (clearly marked DELAYED / EOD or UNAVAILABLE)."""
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Referer": "https://www.nseindia.com"}
    try:
        async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
            await client.get("https://www.nseindia.com", headers=headers)
            r = await client.get("https://www.nseindia.com/api/fiidiiTradeReact", headers=headers)
            if r.status_code == 200:
                rows = r.json()
                if isinstance(rows, list) and rows:
                    fii = next((x for x in rows if "FII" in str(x.get("category", "")).upper()), None)
                    dii = next((x for x in rows if "DII" in str(x.get("category", "")).upper()), None)
                    fii_net = float(str(fii.get("netValue", "0")).replace(",", "")) if fii else 0.0
                    dii_net = float(str(dii.get("netValue", "0")).replace(",", "")) if dii else 0.0
                    bias = "BULLISH" if (fii_net + dii_net) > 500 else ("BEARISH" if (fii_net + dii_net) < -500 else "NEUTRAL")
                    return {
                        "data_status": "DELAYED_EOD",
                        "fii_net_cr": fii_net,
                        "dii_net_cr": dii_net,
                        "bias": bias,
                    }
    except Exception:
        pass
    return {"data_status": "DATA UNAVAILABLE", "fii_net_cr": None, "dii_net_cr": None, "bias": "UNKNOWN"}


def assess_event_and_vix_risk(vix: Optional[float], now_ist: Optional[datetime] = None) -> Dict[str, Any]:
    """Section 1G & 1H: India VIX & Event Risk assessment."""
    now = now_ist or datetime.now(IST)
    today_key = now.strftime("%Y-%m-%d")
    major_event = MAJOR_EVENT_DATES.get(today_key)
    is_expiry = now.weekday() in (1, 3)

    if vix is None:
        vix_regime = "UNKNOWN"
        vix_note = "India VIX unavailable; apply conservative sizing."
    elif vix > 24.0:
        vix_regime = "HIGH_VOLATILITY_SPIKE"
        vix_note = f"India VIX elevated ({vix}); option premiums expensive, require stricter confirmation."
    elif vix < 11.5:
        vix_regime = "LOW_VOLATILITY_COMPRESSION"
        vix_note = f"India VIX compressed ({vix}); breakout moves may lack follow-through."
    else:
        vix_regime = "FAVOURABLE"
        vix_note = f"India VIX balanced ({vix}); suitable for structured option buying."

    return {
        "vix": vix,
        "vix_regime": vix_regime,
        "vix_note": vix_note,
        "major_event": major_event,
        "is_expiry_day": is_expiry,
        "event_risk_level": "HIGH" if major_event else ("MEDIUM" if is_expiry else "LOW"),
    }


def detect_trade_strategy(
    primary_tf: Dict[str, Any],
    htf: Dict[str, Any],
    oc_deep: Dict[str, Any],
    stage_info: Dict[str, Any],
    style: str,
) -> Dict[str, Any]:
    """Section 3: Detect which of the 6 strategies fits best (or RANGE_BOUND / NO_SETUP)."""
    if not primary_tf or primary_tf.get("data_status") != "LIVE":
        return {"strategy": "NONE", "direction": "NO_TRADE", "reason": "Insufficient primary timeframe data."}

    adx = float(primary_tf.get("adx_14") or 0.0)
    rsi = float(primary_tf.get("rsi_14") or 50.0)
    close = float(primary_tf.get("close") or 0.0)
    vwap = float(primary_tf.get("vwap") or close)
    vol_ratio = float(primary_tf.get("volume_ratio") or 1.0)
    res = float(primary_tf.get("resistance") or close)
    sup = float(primary_tf.get("support") or close)
    div = primary_tf.get("divergence") or "NONE"
    htf_trend = htf.get("trend") or "NEUTRAL"

    # Strategy 6: Expiry-Day Analysis
    if stage_info.get("is_expiry_window") and oc_deep.get("data_status") == "LIVE" and oc_deep.get("oi_regime") in (
        "SHORT_COVERING_AND_PUT_WRITING",
        "LONG_UNWINDING_AND_CALL_WRITING",
    ):
        direction = "BUY_CE" if "PUT_WRITING" in oc_deep["oi_regime"] else "BUY_PE"
        return {
            "strategy": "EXPIRY_DAY_GAMMA_MOMENTUM",
            "direction": direction,
            "reason": f"Expiry session {oc_deep['oi_regime']} with ADX {adx}.",
        }

    # Strategy 5: Range-Bound Guard
    if adx < 16.0 and abs(close - vwap) < (primary_tf.get("atr_14") or 10.0) * 0.4:
        return {
            "strategy": "RANGE_BOUND_NO_TRADE",
            "direction": "NO_TRADE",
            "reason": f"Low ADX ({adx}) and price pinned near VWAP ({vwap}); avoid option-buying theta decay.",
        }

    # Strategy 2: Breakout Trading
    if close > res and vol_ratio >= 1.25 and close > vwap:
        return {
            "strategy": "BREAKOUT_TRADING",
            "direction": "BUY_CE",
            "reason": f"Resistance breakout above {res} with {vol_ratio:.2f}x volume above VWAP.",
        }
    if close < sup and vol_ratio >= 1.25 and close < vwap:
        return {
            "strategy": "BREAKDOWN_TRADING",
            "direction": "BUY_PE",
            "reason": f"Support breakdown below {sup} with {vol_ratio:.2f}x volume below VWAP.",
        }

    # Strategy 1: Trend Following
    if primary_tf.get("trend") == "BULLISH" and htf_trend in ("BULLISH", "NEUTRAL") and adx >= 20.0:
        return {
            "strategy": "TREND_FOLLOWING",
            "direction": "BUY_CE",
            "reason": f"Multi-TF bullish EMA/Supertrend alignment above VWAP with ADX {adx}.",
        }
    if primary_tf.get("trend") == "BEARISH" and htf_trend in ("BEARISH", "NEUTRAL") and adx >= 20.0:
        return {
            "strategy": "TREND_FOLLOWING",
            "direction": "BUY_PE",
            "reason": f"Multi-TF bearish EMA/Supertrend alignment below VWAP with ADX {adx}.",
        }

    # Strategy 3: Reversal Trading (must have divergence + VWAP rejection, never RSI alone)
    if div == "POTENTIAL_BULLISH_DIVERGENCE" and close > vwap and rsi > 45:
        return {
            "strategy": "REVERSAL_TRADING",
            "direction": "BUY_CE",
            "reason": "Bullish divergence with VWAP reclaim confirmation.",
        }
    if div == "POTENTIAL_BEARISH_DIVERGENCE" and close < vwap and rsi < 55:
        return {
            "strategy": "REVERSAL_TRADING",
            "direction": "BUY_PE",
            "reason": "Bearish divergence with VWAP rejection confirmation.",
        }

    # Strategy 4: Momentum Scalping
    if style == "SCALPING" and vol_ratio >= 1.2 and abs(float(primary_tf.get("macd_hist") or 0.0)) > 0:
        if primary_tf["ema_9"] > primary_tf["ema_21"] and close > vwap:
            return {"strategy": "MOMENTUM_SCALPING", "direction": "BUY_CE", "reason": "1m/3m EMA9>EMA21 scalp above VWAP."}
        if primary_tf["ema_9"] < primary_tf["ema_21"] and close < vwap:
            return {"strategy": "MOMENTUM_SCALPING", "direction": "BUY_PE", "reason": "1m/3m EMA9<EMA21 scalp below VWAP."}

    return {"strategy": "NO_CLEAR_SETUP", "direction": "NO_TRADE", "reason": "No high-conviction quantitative setup."}


def compute_100_point_score(
    primary_tf: Dict[str, Any],
    mtf_map: Dict[str, Dict[str, Any]],
    oc_deep: Dict[str, Any],
    global_ctx: Dict[str, Any],
    fii_ctx: Dict[str, Any],
    vix_risk: Dict[str, Any],
    target_dir: str,  # BUY_CE | BUY_PE | NO_TRADE
    weights: Optional[Dict[str, int]] = None,
) -> Dict[str, Any]:
    """Section 5: Transparent 100-point setup scoring + 5 independent sub-scores."""
    w = weights or DEFAULT_SCORING_WEIGHTS
    is_ce = target_dir == "BUY_CE"
    is_pe = target_dir == "BUY_PE"

    # 1. Price Action & Trend (20)
    pa = 0.0
    if primary_tf.get("data_status") == "LIVE":
        if (is_ce and primary_tf.get("trend") == "BULLISH") or (is_pe and primary_tf.get("trend") == "BEARISH"):
            pa += w["price_action_trend"] * 0.75
        if (is_ce and primary_tf.get("supertrend_dir") == "BULLISH") or (is_pe and primary_tf.get("supertrend_dir") == "BEARISH"):
            pa += w["price_action_trend"] * 0.25

    # 2. Option Chain & OI (20)
    oc_pts = 0.0
    if oc_deep.get("data_status") == "LIVE":
        if (is_ce and oc_deep.get("oi_bias") == "BULLISH") or (is_pe and oc_deep.get("oi_bias") == "BEARISH"):
            oc_pts = float(w["option_chain_oi"])
        elif oc_deep.get("oi_bias") == "NEUTRAL":
            oc_pts = w["option_chain_oi"] * 0.4

    # 3. Momentum & Volume (15)
    mom = 0.0
    if primary_tf.get("data_status") == "LIVE":
        rsi = float(primary_tf.get("rsi_14") or 50.0)
        vol_r = float(primary_tf.get("volume_ratio") or 1.0)
        if (is_ce and 52 <= rsi <= 72) or (is_pe and 28 <= rsi <= 48):
            mom += w["momentum_volume"] * 0.6
        if vol_r >= 1.1:
            mom += w["momentum_volume"] * 0.4

    # 4. Options Greeks & IV (10) + 8. Liquidity (10)
    contract = oc_deep.get("best_ce_contract") if is_ce else (oc_deep.get("best_pe_contract") if is_pe else None)
    greeks_pts = 0.0
    liq_pts = 0.0
    if contract:
        delta = abs(float((contract.get("greeks") or {}).get("delta") or 0.0))
        if 0.35 <= delta <= 0.65:
            greeks_pts = float(w["options_greeks_iv"])
        else:
            greeks_pts = w["options_greeks_iv"] * 0.5
        liq_pts = min(float(w["liquidity_execution"]), float(contract.get("liquidity_score") or 0.0))

    # 5. Multi-Timeframe Confirmation (10)
    live_tfs = [v for v in mtf_map.values() if v.get("data_status") == "LIVE"]
    aligned = sum(
        1 for v in live_tfs if (is_ce and v.get("trend") == "BULLISH") or (is_pe and v.get("trend") == "BEARISH")
    )
    mtf_pts = round((aligned / max(1, len(live_tfs))) * w["multi_timeframe"], 1) if live_tfs else 0.0

    # 6. Global Sentiment (5)
    glob_pts = 0.0
    if global_ctx.get("data_status") == "LIVE":
        if (is_ce and global_ctx.get("sentiment") == "BULLISH") or (is_pe and global_ctx.get("sentiment") == "BEARISH"):
            glob_pts = float(w["global_sentiment"])
        elif global_ctx.get("sentiment") == "NEUTRAL":
            glob_pts = w["global_sentiment"] * 0.5

    # 7. Institutional (5)
    inst_pts = 0.0
    if fii_ctx.get("data_status") == "DELAYED_EOD":
        if (is_ce and fii_ctx.get("bias") == "BULLISH") or (is_pe and fii_ctx.get("bias") == "BEARISH"):
            inst_pts = float(w["institutional_positioning"])
        else:
            inst_pts = w["institutional_positioning"] * 0.4

    # 9. News & Event Risk (5)
    ev_pts = float(w["news_event_risk"]) if vix_risk.get("event_risk_level") == "LOW" else (
        w["news_event_risk"] * 0.5 if vix_risk.get("event_risk_level") == "MEDIUM" else 0.0
    )

    total_score = round(pa + oc_pts + mom + greeks_pts + mtf_pts + glob_pts + inst_pts + liq_pts + ev_pts, 1)

    # Data quality score (explicitly reduced when NSE Option Chain or FII/Macro unavailable)
    dq = 40.0 if primary_tf.get("data_status") == "LIVE" else 0.0
    dq += 25.0 if oc_deep.get("data_status") == "LIVE" else 0.0
    dq += 15.0 if len(live_tfs) >= 3 else 5.0
    dq += 10.0 if global_ctx.get("data_status") == "LIVE" else 0.0
    dq += 10.0 if fii_ctx.get("data_status") == "DELAYED_EOD" else 0.0

    tech_score = round(((pa + mom + mtf_pts) / max(1, w["price_action_trend"] + w["momentum_volume"] + w["multi_timeframe"])) * 100.0, 1)
    contract_score = round(((greeks_pts + liq_pts) / max(1, w["options_greeks_iv"] + w["liquidity_execution"])) * 100.0, 1) if contract else 0.0

    return {
        "overall_setup_score": total_score,
        "breakdown": {
            "price_action_trend": round(pa, 1),
            "option_chain_oi": round(oc_pts, 1),
            "momentum_volume": round(mom, 1),
            "options_greeks_iv": round(greeks_pts, 1),
            "multi_timeframe": round(mtf_pts, 1),
            "global_sentiment": round(glob_pts, 1),
            "institutional_positioning": round(inst_pts, 1),
            "liquidity_execution": round(liq_pts, 1),
            "news_event_risk": round(ev_pts, 1),
        },
        "sub_scores": {
            "technical_setup_score": tech_score,
            "option_contract_quality_score": contract_score,
            "data_quality_score": round(dq, 1),
        },
    }
