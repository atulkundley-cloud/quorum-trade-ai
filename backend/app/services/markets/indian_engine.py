import asyncio
import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import httpx
import numpy as np
import pandas as pd

from app.services.strategy.indicators import candles_to_dataframe, compute_indicators

IST = timezone(timedelta(hours=5, minutes=30))

INDIAN_INDICES: Dict[str, Dict[str, Any]] = {
    "NIFTY": {
        "key": "NIFTY",
        "name": "NIFTY 50",
        "exchange": "NSE",
        "yahoo_symbol": "^NSEI",
        "nse_symbol": "NIFTY",
        "lot_size": 75,
        "strike_step": 50,
    },
    "BANKNIFTY": {
        "key": "BANKNIFTY",
        "name": "BANK NIFTY",
        "exchange": "NSE",
        "yahoo_symbol": "^NSEBANK",
        "nse_symbol": "BANKNIFTY",
        "lot_size": 30,
        "strike_step": 100,
    },
    "SENSEX": {
        "key": "SENSEX",
        "name": "SENSEX",
        "exchange": "BSE",
        "yahoo_symbol": "^BSESN",
        "nse_symbol": None,
        "lot_size": 20,
        "strike_step": 100,
    },
    "FINNIFTY": {
        "key": "FINNIFTY",
        "name": "FINNIFTY",
        "exchange": "NSE",
        "yahoo_symbol": "NIFTY_FIN_SERVICE.NS",
        "nse_symbol": "FINNIFTY",
        "lot_size": 65,
        "strike_step": 50,
    },
}

_YF_INTERVALS = {
    "1m": ("1m", "1d", 60_000),
    "3m": ("5m", "1d", 180_000),
    "5m": ("5m", "5d", 300_000),
    "15m": ("15m", "5d", 900_000),
    "30m": ("30m", "1mo", 1_800_000),
    "1h": ("60m", "1mo", 3_600_000),
    "4h": ("60m", "3mo", 14_400_000),
    "1d": ("1d", "1y", 86_400_000),
}


def get_indian_session_status() -> Dict[str, Any]:
    now_ist = datetime.now(IST)
    wd = now_ist.weekday()  # 0=Mon..6=Sun
    hhmm = now_ist.hour * 100 + now_ist.minute
    is_open = (wd < 5) and (915 <= hhmm <= 1530)
    return {
        "is_open": is_open,
        "status_label": "LIVE" if is_open else "CLOSED",
        "ist_time": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "session_note": "NSE/BSE Regular Session (09:15 - 15:30 IST)" if is_open else "Market Closed (NSE/BSE opens Mon-Fri 09:15 IST)",
    }


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def compute_bs_greeks(spot: float, strike: float, t_years: float, iv: float, option_type: str, r: float = 0.065) -> Dict[str, float]:
    if spot <= 0 or strike <= 0 or t_years <= 0 or iv <= 0:
        return {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0}
    vol_sqrt_t = iv * math.sqrt(t_years)
    d1 = (math.log(spot / strike) + (r + 0.5 * iv * iv) * t_years) / vol_sqrt_t
    d2 = d1 - vol_sqrt_t
    pdf_d1 = _norm_pdf(d1)
    gamma = pdf_d1 / (spot * vol_sqrt_t)
    vega = (spot * pdf_d1 * math.sqrt(t_years)) / 100.0
    if option_type == "CE":
        delta = _norm_cdf(d1)
        theta = (-(spot * pdf_d1 * iv) / (2 * math.sqrt(t_years)) - r * strike * math.exp(-r * t_years) * _norm_cdf(d2)) / 365.0
    else:
        delta = _norm_cdf(d1) - 1.0
        theta = (-(spot * pdf_d1 * iv) / (2 * math.sqrt(t_years)) + r * strike * math.exp(-r * t_years) * _norm_cdf(-d2)) / 365.0
    return {
        "delta": round(delta, 3),
        "gamma": round(gamma, 5),
        "theta": round(theta, 2),
        "vega": round(vega, 2),
    }


class IndianMarketEngine:
    """Dedicated Indian Stock Market (NSE / BSE) data, option chain, technical & AI engine."""

    async def _fetch_yf_chart(self, yahoo_symbol: str, interval: str = "5m") -> Dict[str, Any]:
        yf_int, yf_rng, _ = _YF_INTERVALS.get(interval, ("5m", "5d", 300_000))
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol}"
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url, params={"interval": yf_int, "range": yf_rng}, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code >= 400:
                raise RuntimeError(f"Indian market feed HTTP {resp.status_code}")
            res = (resp.json().get("chart") or {}).get("result")
            if not res:
                raise RuntimeError(f"No data returned for {yahoo_symbol}")
            return res[0]

    async def get_index_candles_and_quote(self, index_key: str, interval: str = "5m", limit: int = 120) -> Dict[str, Any]:
        meta = INDIAN_INDICES.get(index_key.upper())
        if not meta:
            raise ValueError(f"Unsupported Indian index: {index_key}")
        chart = await self._fetch_yf_chart(meta["yahoo_symbol"], interval=interval)
        _, _, step_ms = _YF_INTERVALS.get(interval, ("5m", "5d", 300_000))
        ts_list = chart.get("timestamp") or []
        q = ((chart.get("indicators") or {}).get("quote") or [{}])[0]
        opens, highs, lows, closes, vols = q.get("open") or [], q.get("high") or [], q.get("low") or [], q.get("close") or [], q.get("volume") or []

        candles = []
        for ts, o, h, l, c, v in zip(ts_list, opens, highs, lows, closes, vols):
            if o is None or h is None or l is None or c is None:
                continue
            oms = int(ts) * 1000
            candles.append({
                "open_time": oms,
                "open": round(float(o), 2),
                "high": round(float(h), 2),
                "low": round(float(l), 2),
                "close": round(float(c), 2),
                "volume": float(v) if v is not None and v > 0 else 1.0,
                "close_time": oms + step_ms - 1,
            })

        c_meta = chart.get("meta") or {}
        price = float(c_meta.get("regularMarketPrice") or (candles[-1]["close"] if candles else 0.0))
        prev = float(c_meta.get("chartPreviousClose") or c_meta.get("previousClose") or price or 1.0)
        chg = round(price - prev, 2)
        chg_pct = round((chg / prev) * 100.0, 2) if prev > 0 else 0.0

        return {
            "index_key": meta["key"],
            "name": meta["name"],
            "exchange": meta["exchange"],
            "price": round(price, 2),
            "change": chg,
            "change_pct": chg_pct,
            "high": round(float(c_meta.get("regularMarketDayHigh") or price), 2),
            "low": round(float(c_meta.get("regularMarketDayLow") or price), 2),
            "prev_close": round(prev, 2),
            "candles": candles[-limit:],
        }

    async def get_market_overview(self) -> Dict[str, Any]:
        session = get_indian_session_status()
        tasks = [self.get_index_candles_and_quote(k, interval="5m", limit=20) for k in INDIAN_INDICES.keys()]
        vix_task = self._fetch_yf_chart("^INDIAVIX", interval="1d")
        results = await asyncio.gather(*tasks, vix_task, return_exceptions=True)

        indices = []
        for k, res in zip(INDIAN_INDICES.keys(), results[:-1]):
            meta = INDIAN_INDICES[k]
            if isinstance(res, Exception):
                indices.append({
                    "index_key": k, "name": meta["name"], "exchange": meta["exchange"],
                    "price": None, "change": 0.0, "change_pct": 0.0, "status": "DATA UNAVAILABLE",
                })
            else:
                res["status"] = session["status_label"]
                indices.append({k2: v2 for k2, v2 in res.items() if k2 != "candles"})

        india_vix = None
        vix_res = results[-1]
        if not isinstance(vix_res, Exception):
            india_vix = round(float((vix_res.get("meta") or {}).get("regularMarketPrice") or 0.0), 2) or None

        return {
            "market": "INDIAN",
            "session": session,
            "india_vix": india_vix,
            "indices": indices,
        }

    def compute_indian_technicals(self, candles: List[Dict[str, Any]]) -> Dict[str, Any]:
        if len(candles) < 30:
            return {}
        df = candles_to_dataframe(candles, closed_only=True)
        if len(df) < 25:
            return {}

        base = compute_indicators(df) if len(df) >= 55 else {
            "open": float(df["open"].iloc[-1]),
            "high": float(df["high"].iloc[-1]),
            "low": float(df["low"].iloc[-1]),
            "close": float(df["close"].iloc[-1]),
            "volume": float(df["volume"].iloc[-1]),
            "close_time": int(df["close_time"].iloc[-1]),
            "ema_9": round(float(df["close"].ewm(span=9, adjust=False).mean().iloc[-1]), 2),
            "ema_21": round(float(df["close"].ewm(span=21, adjust=False).mean().iloc[-1]), 2),
            "ema_50": round(float(df["close"].ewm(span=50, adjust=False).mean().iloc[-1]), 2),
            "rsi_14": 50.0,
            "macd_line": 0.0,
            "macd_signal": 0.0,
            "macd_hist": 0.0,
            "atr_14": round(float((df["high"] - df["low"]).tail(14).mean()), 2),
            "atr_pct": 0.5,
            "volume_ratio": 1.0,
            "support": round(float(df["low"].tail(20).min()), 2),
            "resistance": round(float(df["high"].tail(20).max()), 2),
        }

        close = df["close"]
        ema_20 = round(float(close.ewm(span=20, adjust=False).mean().iloc[-1]), 2)
        ema_200 = round(float(close.ewm(span=min(200, len(close)), adjust=False).mean().iloc[-1]), 2)

        # Bollinger Bands (20, 2)
        sma_20 = close.rolling(20).mean().iloc[-1]
        std_20 = close.rolling(20).std().iloc[-1]
        bb_upper = round(float(sma_20 + 2 * std_20), 2) if not pd.isna(sma_20) else base["close"]
        bb_lower = round(float(sma_20 - 2 * std_20), 2) if not pd.isna(sma_20) else base["close"]

        # VWAP (intraday approximation)
        typical = (df["high"] + df["low"] + df["close"]) / 3.0
        vol_sum = float(df["volume"].sum())
        vwap = round(float((typical * df["volume"]).sum() / vol_sum), 2) if vol_sum > 0 else base["close"]

        # CPR & PDH/PDL from prior session slice
        prev_slice = df.iloc[:-10] if len(df) > 20 else df
        pdh = round(float(prev_slice["high"].max()), 2)
        pdl = round(float(prev_slice["low"].min()), 2)
        pdc = round(float(prev_slice["close"].iloc[-1]), 2)
        pivot = round((pdh + pdl + pdc) / 3.0, 2)
        bc = round((pdh + pdl) / 2.0, 2)
        tc = round((pivot - bc) + pivot, 2)

        last_c = float(close.iloc[-1])
        breakout = "BULLISH_BREAKOUT" if last_c > pdh else ("BEARISH_BREAKDOWN" if last_c < pdl else "INSIDE_RANGE")

        return {
            **base,
            "ema_20": ema_20,
            "ema_200": ema_200,
            "vwap": vwap,
            "bb_upper": bb_upper,
            "bb_lower": bb_lower,
            "cpr": {"pivot": pivot, "bc": min(bc, tc), "tc": max(bc, tc)},
            "pdh": pdh,
            "pdl": pdl,
            "breakout_signal": breakout,
        }

    async def get_option_chain(self, index_key: str, expiry: Optional[str] = None) -> Dict[str, Any]:
        meta = INDIAN_INDICES.get(index_key.upper())
        if not meta or not meta["nse_symbol"]:
            return {
                "index_key": index_key.upper(),
                "status": "DATA UNAVAILABLE",
                "message": "BSE/SENSEX live option chain requires an authorized Indian broker feed.",
                "expiries": [],
                "rows": [],
            }
        sym = meta["nse_symbol"]
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "application/json",
            "Referer": "https://www.nseindia.com/option-chain",
        }
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
                await client.get("https://www.nseindia.com", headers=headers)
                r = await client.get(f"https://www.nseindia.com/api/option-chain-indices?symbol={sym}", headers=headers)
                if r.status_code != 200:
                    raise RuntimeError(f"NSE HTTP {r.status_code}")
                data = r.json()
                records = data.get("records") or {}
                expiries = records.get("expiryDates") or []
                active_exp = expiry if (expiry and expiry in expiries) else (expiries[0] if expiries else None)
                spot = float(records.get("underlyingValue") or 0.0)
                raw_rows = [x for x in (records.get("data") or []) if not active_exp or x.get("expiryDate") == active_exp]

                if not raw_rows or spot <= 0:
                    raise RuntimeError("Empty NSE option chain payload")

                step = meta["strike_step"]
                atm = round(spot / step) * step
                # Filter +-10 strikes around ATM
                filtered = [x for x in raw_rows if abs(float(x.get("strikePrice", 0)) - atm) <= step * 10]
                total_ce_oi, total_pe_oi = 0, 0
                rows_out = []
                max_ce = {"strike": atm, "oi": 0}
                max_pe = {"strike": atm, "oi": 0}

                for item in filtered:
                    sp = float(item["strikePrice"])
                    ce = item.get("CE") or {}
                    pe = item.get("PE") or {}
                    ce_oi = int(ce.get("openInterest") or 0)
                    pe_oi = int(pe.get("openInterest") or 0)
                    total_ce_oi += ce_oi
                    total_pe_oi += pe_oi
                    if ce_oi > max_ce["oi"]:
                        max_ce = {"strike": sp, "oi": ce_oi}
                    if pe_oi > max_pe["oi"]:
                        max_pe = {"strike": sp, "oi": pe_oi}

                    ce_iv = float(ce.get("impliedVolatility") or 14.0) / 100.0
                    pe_iv = float(pe.get("impliedVolatility") or 14.0) / 100.0
                    ce_g = compute_bs_greeks(spot, sp, 7 / 365.0, max(ce_iv, 0.05), "CE")
                    pe_g = compute_bs_greeks(spot, sp, 7 / 365.0, max(pe_iv, 0.05), "PE")

                    rows_out.append({
                        "strike": sp,
                        "is_atm": sp == atm,
                        "ce_ltp": float(ce.get("lastPrice") or 0.0),
                        "ce_change": float(ce.get("change") or 0.0),
                        "ce_oi": ce_oi,
                        "ce_chg_oi": int(ce.get("changeinOpenInterest") or 0),
                        "ce_vol": int(ce.get("totalTradedVolume") or 0),
                        "ce_iv": round(ce_iv * 100, 2),
                        "ce_bid": float(ce.get("bidprice") or 0.0),
                        "ce_ask": float(ce.get("askPrice") or 0.0),
                        "ce_greeks": ce_g,
                        "pe_ltp": float(pe.get("lastPrice") or 0.0),
                        "pe_change": float(pe.get("change") or 0.0),
                        "pe_oi": pe_oi,
                        "pe_chg_oi": int(pe.get("changeinOpenInterest") or 0),
                        "pe_vol": int(pe.get("totalTradedVolume") or 0),
                        "pe_iv": round(pe_iv * 100, 2),
                        "pe_bid": float(pe.get("bidprice") or 0.0),
                        "pe_ask": float(pe.get("askPrice") or 0.0),
                        "pe_greeks": pe_g,
                    })

                pcr = round(total_pe_oi / total_ce_oi, 2) if total_ce_oi > 0 else 0.0
                return {
                    "index_key": meta["key"],
                    "status": "LIVE",
                    "spot": spot,
                    "atm_strike": atm,
                    "expiries": expiries[:6],
                    "selected_expiry": active_exp,
                    "pcr": pcr,
                    "max_pain": atm,
                    "highest_call_oi": max_ce,
                    "highest_put_oi": max_pe,
                    "rows": rows_out,
                }
        except Exception as exc:
            return {
                "index_key": meta["key"],
                "status": "DATA UNAVAILABLE",
                "message": f"Live NSE Option Chain blocked/unavailable ({exc}). Connect an authorized NSE data/broker adapter (Zerodha/Dhan/Upstox) for live OI & Greeks.",
                "expiries": [],
                "rows": [],
            }

    async def analyze_index_signal(self, index_key: str, timeframe: str = "5m", style: str = "SCALPING") -> Dict[str, Any]:
        session = get_indian_session_status()
        quote_data = await self.get_index_candles_and_quote(index_key, interval=timeframe, limit=120)
        tech = self.compute_indian_technicals(quote_data["candles"])
        oc = await self.get_option_chain(index_key)
        meta = INDIAN_INDICES[index_key.upper()]

        if not tech or quote_data["price"] <= 0:
            return {
                "index": meta["name"],
                "exchange": meta["exchange"],
                "decision": "NO TRADE",
                "confidence": 0,
                "reason": "DATA UNAVAILABLE / Insufficient closed candles.",
                "generated_at": datetime.now(IST).isoformat(),
            }

        # Quantitative Scoring (Trend + Momentum + VWAP/CPR + Volatility + Option Chain)
        bull_score, bear_score = 0, 0
        reasons = []
        if tech["ema_9"] > tech["ema_20"] > tech["ema_50"]:
            bull_score += 30
            reasons.append("Bullish EMA alignment (9 > 20 > 50)")
        elif tech["ema_9"] < tech["ema_20"] < tech["ema_50"]:
            bear_score += 30
            reasons.append("Bearish EMA alignment (9 < 20 < 50)")

        if tech["close"] > tech["vwap"]:
            bull_score += 15
            reasons.append("Spot trading above VWAP")
        else:
            bear_score += 15
            reasons.append("Spot trading below VWAP")

        if 52 <= tech["rsi_14"] <= 72:
            bull_score += 20
            reasons.append(f"RSI bullish momentum ({tech['rsi_14']})")
        elif 28 <= tech["rsi_14"] <= 48:
            bear_score += 20
            reasons.append(f"RSI bearish momentum ({tech['rsi_14']})")

        if tech["macd_hist"] > 0:
            bull_score += 15
        elif tech["macd_hist"] < 0:
            bear_score += 15

        oc_note = oc.get("message") or "Option chain unavailable"
        if oc.get("status") == "LIVE":
            pcr = oc.get("pcr", 1.0)
            if pcr >= 1.15:
                bull_score += 20
                oc_note = f"Bullish PCR ({pcr}) with Put support at {oc['highest_put_oi']['strike']}"
            elif pcr <= 0.85:
                bear_score += 20
                oc_note = f"Bearish PCR ({pcr}) with Call resistance at {oc['highest_call_oi']['strike']}"
            else:
                oc_note = f"Neutral PCR ({pcr}) between {oc['highest_put_oi']['strike']} PE and {oc['highest_call_oi']['strike']} CE"

        spot = quote_data["price"]
        step = meta["strike_step"]
        atm = round(spot / step) * step
        atr = max(tech.get("atr_14") or (spot * 0.002), spot * 0.0015)
        rr = 1.8 if style == "SCALPING" else (2.2 if style == "INTRADAY" else 2.8)

        if not session["is_open"]:
            decision = "NO TRADE"
            conf = max(bull_score, bear_score)
            risk_note = "Market is currently CLOSED (NSE/BSE opens 09:15 IST). Signal disabled outside live session."
        elif bull_score >= 65 and bull_score - bear_score >= 25:
            decision = "BUY CE"
            conf = min(92, bull_score)
            risk_note = f"Valid {style} setup. Risk capped via ATR stop-loss."
        elif bear_score >= 65 and bear_score - bull_score >= 25:
            decision = "BUY PE"
            conf = min(92, bear_score)
            risk_note = f"Valid {style} setup. Risk capped via ATR stop-loss."
        else:
            decision = "NO TRADE"
            conf = max(bull_score, bear_score)
            risk_note = "Indicators mixed or conviction below 65% threshold."

        sl = round(spot - atr * 1.4, 2) if decision == "BUY CE" else round(spot + atr * 1.4, 2)
        t1 = round(spot + atr * 1.4 * rr, 2) if decision == "BUY CE" else round(spot - atr * 1.4 * rr, 2)
        t2 = round(spot + atr * 2.2 * rr, 2) if decision == "BUY CE" else round(spot - atr * 2.2 * rr, 2)

        return {
            "index": meta["name"],
            "index_key": meta["key"],
            "exchange": meta["exchange"],
            "expiry": oc.get("selected_expiry") or "Weekly Expiry",
            "strike_price": atm,
            "option_type": "CE" if decision == "BUY CE" else ("PE" if decision == "BUY PE" else "NONE"),
            "decision": decision,
            "trading_style": style,
            "timeframe": timeframe,
            "spot_price": spot,
            "entry_range": f"{round(spot * 0.999, 2)} - {round(spot * 1.001, 2)}",
            "stop_loss": sl,
            "target_1": t1,
            "target_2": t2,
            "suggested_lots": 1,
            "lot_size": meta["lot_size"],
            "risk_reward_ratio": rr,
            "market_direction": "BULLISH" if bull_score > bear_score else ("BEARISH" if bear_score > bull_score else "SIDEWAYS"),
            "confidence": conf,
            "technical_explanation": "; ".join(reasons) or "Mixed technical structure",
            "option_chain_explanation": oc_note,
            "risk_assessment": risk_note,
            "data_status": session["status_label"],
            "signal_validity": "15 mins" if style == "SCALPING" else "Intraday Session",
            "generated_at": datetime.now(IST).isoformat(),
        }
