import asyncio
import json
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import httpx
import pandas as pd
from sqlalchemy.orm import Session

from app.core.security import decrypt_secret
from app.db.models import AIConsensus, Notification, User
from app.services.ai.consensus import UnanimousConsensusEngine
from app.services.ai.shared import resolve_effective_ai_providers
from app.services.markets.indian_quant import (
    IST,
    analyze_previous_session,
    assess_event_and_vix_risk,
    classify_market_stage,
    compute_100_point_score,
    compute_tf_snapshot,
    deep_analyze_option_chain,
    detect_trade_strategy,
    fetch_fii_dii_context,
    fetch_global_macro_context,
)
from app.services.notifications.service import NotificationService
from app.services.strategy.indicators import candles_to_dataframe, compute_indicators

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
    "1m": ("1m", "5d", 60_000),
    "3m": ("5m", "5d", 180_000),
    "5m": ("5m", "1mo", 300_000),
    "15m": ("15m", "1mo", 900_000),
    "30m": ("30m", "1mo", 1_800_000),
    "1h": ("60m", "3mo", 3_600_000),
    "4h": ("60m", "6mo", 14_400_000),
    "1d": ("1d", "2y", 86_400_000),
}

AI_INDIAN_ROLES = {
    "openai": "GPT — Market structure, trend, sentiment, technical analysis and trade direction.",
    "anthropic": "CLAUDE — Risk assessment, probability of failure, alternative scenarios and trade validation.",
    "gemini": "GEMINI — Momentum, patterns, multi-timeframe confirmation and market behaviour.",
    "deepseek": "DEEPSEEK — Quantitative analysis, statistical validation, indicators and numerical risk/reward calculations.",
}


def get_indian_session_status() -> Dict[str, Any]:
    now_ist = datetime.now(IST)
    wd = now_ist.weekday()
    hhmm = now_ist.hour * 100 + now_ist.minute
    is_open = (wd < 5) and (915 <= hhmm <= 1530)
    stage = classify_market_stage(now_ist)
    return {
        "is_open": is_open,
        "status_label": "LIVE" if is_open else "CLOSED",
        "ist_time": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "stage": stage["stage"],
        "stage_label": stage["label"],
        "live_entries_allowed": stage["live_entries_allowed"],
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


def _extract_json_block(text: str) -> Optional[Dict[str, Any]]:
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                return None
    return None


class IndianMarketEngine:
    """Dedicated Indian Stock Market (NSE / BSE) data, option chain, quant & 4-AI engine."""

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
        # Always prefer yesterday's close (previousClose), NOT chartPreviousClose (which is start of multi-day range!)
        prev = float(c_meta.get("previousClose") or c_meta.get("regularMarketPreviousClose") or c_meta.get("chartPreviousClose") or price or 1.0)
        if not c_meta.get("previousClose") and len(candles) >= 2:
            # Compute previous calendar day's last candle close accurately
            last_day = datetime.fromtimestamp(candles[-1]["open_time"] / 1000.0, tz=IST).date()
            prev_day_candles = [
                x for x in candles if datetime.fromtimestamp(x["open_time"] / 1000.0, tz=IST).date() < last_day
            ]
            if prev_day_candles:
                prev = float(prev_day_candles[-1]["close"])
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

        sma_20 = close.rolling(20).mean().iloc[-1]
        std_20 = close.rolling(20).std().iloc[-1]
        bb_upper = round(float(sma_20 + 2 * std_20), 2) if not pd.isna(sma_20) else base["close"]
        bb_lower = round(float(sma_20 - 2 * std_20), 2) if not pd.isna(sma_20) else base["close"]

        typical = (df["high"] + df["low"] + df["close"]) / 3.0
        vol_sum = float(df["volume"].sum())
        vwap = round(float((typical * df["volume"]).sum() / vol_sum), 2) if vol_sum > 0 else base["close"]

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
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept": "application/json,text/plain,*/*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.nseindia.com/option-chain",
        }
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                await client.get("https://www.nseindia.com/option-chain", headers=headers)

                # Primary: NSE v3 option-chain flow (classic option-chain-indices returns 404)
                expiries: List[str] = []
                active_exp: Optional[str] = expiry
                data: Optional[Dict[str, Any]] = None
                try:
                    info_r = await client.get(
                        f"https://www.nseindia.com/api/option-chain-contract-info?symbol={sym}",
                        headers=headers,
                    )
                    if info_r.status_code == 200:
                        expiries = (info_r.json() or {}).get("expiryDates") or []
                        if not active_exp or active_exp not in expiries:
                            active_exp = expiries[0] if expiries else None
                    if active_exp:
                        v3_r = await client.get(
                            f"https://www.nseindia.com/api/option-chain-v3?type=Indices&symbol={sym}&expiry={active_exp}",
                            headers=headers,
                        )
                        if v3_r.status_code == 200:
                            data = v3_r.json()
                except Exception:
                    data = None

                # Fallback: legacy endpoint if v3 wasn't returned
                if not data:
                    r = await client.get(
                        f"https://www.nseindia.com/api/option-chain-indices?symbol={sym}",
                        headers=headers,
                    )
                    if r.status_code != 200:
                        raise RuntimeError(f"NSE HTTP {r.status_code}")
                    data = r.json()

                records = data.get("records") or {}
                if not expiries:
                    expiries = records.get("expiryDates") or []
                active_exp = expiry if (expiry and expiry in expiries) else (active_exp or (expiries[0] if expiries else None))
                spot = float(records.get("underlyingValue") or 0.0)
                raw_rows = [
                    x for x in (records.get("data") or [])
                    if not active_exp or not x.get("expiryDate") or x.get("expiryDate") == active_exp
                ]

                if not raw_rows or spot <= 0:
                    raise RuntimeError("Empty NSE option chain payload")

                # Compute time-to-expiry in years from active_exp (e.g., '22-Dec-2026')
                t_years = 7.0 / 365.0
                if active_exp:
                    try:
                        exp_dt = datetime.strptime(active_exp, "%d-%b-%Y").replace(hour=15, minute=30, tzinfo=IST)
                        secs = max(3600.0, (exp_dt - datetime.now(IST)).total_seconds())
                        t_years = secs / (365.0 * 86400.0)
                    except Exception:
                        t_years = 7.0 / 365.0

                step = meta["strike_step"]
                atm = round(spot / step) * step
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
                    ce_g = compute_bs_greeks(spot, sp, t_years, max(ce_iv, 0.05), "CE")
                    pe_g = compute_bs_greeks(spot, sp, t_years, max(pe_iv, 0.05), "PE")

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
                "message": f"Live NSE Option Chain unavailable ({exc}). Connect an authorized NSE data/broker adapter for live OI & Greeks.",
                "expiries": [],
                "rows": [],
            }

    async def _run_four_ai_agents(
        self,
        db: Optional[Session],
        user: Optional[User],
        snapshot: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Section 4: Run GPT, Claude, Gemini & DeepSeek independently on the same timestamped snapshot."""
        target_keys = ("openai", "anthropic", "gemini", "deepseek")
        if db is None or user is None:
            return {
                "status": "UNAVAILABLE",
                "enabled_count": 0,
                "agreement_count": 0,
                "consensus_direction": "NO_TRADE",
                "opinions": {k: {"decision": "UNAVAILABLE", "reason": "No user/DB context for AI credentials."} for k in target_keys},
            }

        providers = resolve_effective_ai_providers(db, user)
        prov_map = {p.provider_key: p for p in providers if p.provider_key in target_keys}

        async def _call_one(pk: str) -> tuple[str, Dict[str, Any]]:
            p = prov_map.get(pk)
            if not p or not p.enabled or not p.encrypted_api_key:
                return pk, {"decision": "UNAVAILABLE", "confidence": 0, "reason": f"{pk.upper()} not enabled or API key not configured."}
            try:
                api_key = decrypt_secret(p.encrypted_api_key)
                inst = UnanimousConsensusEngine.build_provider(
                    provider_key=pk,
                    api_key=api_key,
                    model_name=p.model_name,
                    timeout_seconds=p.timeout_seconds,
                    max_retries=p.max_retries,
                    temperature=p.temperature,
                )
                role_desc = AI_INDIAN_ROLES[pk]
                prompt = (
                    f"Role: {role_desc}\n"
                    "Analyze this timestamped Indian Index Options market snapshot independently.\n"
                    "Respond strictly with valid JSON containing keys: "
                    "direction (BUY_CE | BUY_PE | NO_TRADE), strategy, strike, expiry, "
                    "entry_conditions, stop_loss, targets, supporting_evidence, contradicting_evidence, "
                    "risk_factors, confidence (0-100), invalidation_conditions.\n"
                    f"Snapshot:\n{json.dumps(snapshot, default=str)}"
                )
                raw = await asyncio.wait_for(inst._call_api(prompt), timeout=p.timeout_seconds)
                parsed = _extract_json_block(raw) or {}
                dec = str(parsed.get("direction", "NO_TRADE")).upper().replace(" ", "_")
                if dec not in ("BUY_CE", "BUY_PE", "NO_TRADE"):
                    dec = "NO_TRADE"
                return pk, {
                    "model": p.model_name,
                    "decision": dec,
                    "confidence": float(parsed.get("confidence") or 0),
                    "strategy": parsed.get("strategy", ""),
                    "supporting_evidence": parsed.get("supporting_evidence", []),
                    "contradicting_evidence": parsed.get("contradicting_evidence", []),
                    "risk_factors": parsed.get("risk_factors", []),
                    "invalidation_conditions": parsed.get("invalidation_conditions", ""),
                }
            except Exception as exc:
                return pk, {"decision": "ERROR", "confidence": 0, "reason": str(exc)}

        pairs = await asyncio.gather(*[_call_one(k) for k in target_keys])
        opinions = dict(pairs)
        valid_decs = [v["decision"] for v in opinions.values() if v.get("decision") in ("BUY_CE", "BUY_PE", "NO_TRADE")]
        ce_cnt = sum(1 for d in valid_decs if d == "BUY_CE")
        pe_cnt = sum(1 for d in valid_decs if d == "BUY_PE")

        if ce_cnt == 4:
            cons_dir, agree = "BUY_CE", 4
        elif pe_cnt == 4:
            cons_dir, agree = "BUY_PE", 4
        elif ce_cnt == 3 and len(valid_decs) == 4:
            cons_dir, agree = "CONDITIONAL_BUY_CE", 3
        elif pe_cnt == 3 and len(valid_decs) == 4:
            cons_dir, agree = "CONDITIONAL_BUY_PE", 3
        else:
            cons_dir = "NO_TRADE"
            agree = max(ce_cnt, pe_cnt)

        return {
            "status": "OK" if len(valid_decs) == 4 else "PARTIAL_OR_UNAVAILABLE",
            "enabled_count": len(valid_decs),
            "agreement_count": agree,
            "consensus_direction": cons_dir,
            "opinions": opinions,
        }

    async def analyze_index_signal(
        self,
        index_key: str,
        timeframe: str = "5m",
        style: str = "SCALPING",
        db: Optional[Session] = None,
        user: Optional[User] = None,
        allow_three_of_four: bool = False,
        scoring_weights: Optional[Dict[str, int]] = None,
    ) -> Dict[str, Any]:
        session = get_indian_session_status()
        meta = INDIAN_INDICES[index_key.upper()]

        # Fetch Multi-Timeframe, Daily, Option Chain, Macro, FII/DII & VIX concurrently
        tf_list = ["1m", "5m", "15m", "1h", "1d"]
        tf_tasks = [self.get_index_candles_and_quote(index_key, interval=tf, limit=120) for tf in tf_list]
        oc_task = self.get_option_chain(index_key)
        glob_task = fetch_global_macro_context()
        fii_task = fetch_fii_dii_context()
        vix_task = self._fetch_yf_chart("^INDIAVIX", interval="1d")

        results = await asyncio.gather(*tf_tasks, oc_task, glob_task, fii_task, vix_task, return_exceptions=True)

        tf_quotes: Dict[str, Any] = {}
        mtf_map: Dict[str, Dict[str, Any]] = {}
        for tf, res in zip(tf_list, results[:len(tf_list)]):
            if not isinstance(res, Exception):
                tf_quotes[tf] = res
                mtf_map[tf] = compute_tf_snapshot(res.get("candles") or [], tf)
            else:
                mtf_map[tf] = {"timeframe": tf, "data_status": "DATA UNAVAILABLE"}

        oc = results[len(tf_list)] if not isinstance(results[len(tf_list)], Exception) else {"status": "DATA UNAVAILABLE", "rows": []}
        global_ctx = results[len(tf_list) + 1] if not isinstance(results[len(tf_list) + 1], Exception) else {"data_status": "DATA UNAVAILABLE"}
        fii_ctx = results[len(tf_list) + 2] if not isinstance(results[len(tf_list) + 2], Exception) else {"data_status": "DATA UNAVAILABLE"}
        vix_raw = results[len(tf_list) + 3]
        india_vix = None
        if not isinstance(vix_raw, Exception):
            india_vix = round(float((vix_raw.get("meta") or {}).get("regularMarketPrice") or 0.0), 2) or None

        primary_quote = tf_quotes.get(timeframe) or tf_quotes.get("5m") or {}
        primary_tf = mtf_map.get(timeframe) or mtf_map.get("5m") or {"data_status": "DATA UNAVAILABLE"}
        htf = mtf_map.get("15m") or mtf_map.get("1h") or {"data_status": "DATA UNAVAILABLE"}
        daily_candles = (tf_quotes.get("1d") or {}).get("candles") or []
        prev_session = analyze_previous_session(daily_candles, (tf_quotes.get("5m") or {}).get("candles"))

        spot = float(primary_quote.get("price") or 0.0)
        if primary_tf.get("data_status") != "LIVE" or spot <= 0:
            return {
                "index": meta["name"],
                "index_key": meta["key"],
                "exchange": meta["exchange"],
                "decision": "NO TRADE",
                "confidence": 0,
                "technical_explanation": "DATA UNAVAILABLE / Insufficient closed candles.",
                "option_chain_explanation": "Option chain unavailable",
                "risk_assessment": "Critical market data unavailable — NO TRADE enforced.",
                "data_status": "DATA UNAVAILABLE",
                "generated_at": datetime.now(IST).isoformat(),
            }

        oc_deep = deep_analyze_option_chain(oc, spot, float(primary_quote.get("change_pct") or 0.0))
        vix_risk = assess_event_and_vix_risk(india_vix)
        stage_info = classify_market_stage()
        strat = detect_trade_strategy(primary_tf, htf, oc_deep, stage_info, style)

        target_dir = strat["direction"] if strat["direction"] in ("BUY_CE", "BUY_PE") else "NO_TRADE"
        scoring = compute_100_point_score(primary_tf, mtf_map, oc_deep, global_ctx, fii_ctx, vix_risk, target_dir, scoring_weights)

        snapshot_for_ai = {
            "timestamp_ist": datetime.now(IST).isoformat(),
            "index": meta["name"],
            "spot_price": spot,
            "timeframe": timeframe,
            "trading_style": style,
            "stage": stage_info,
            "previous_session": prev_session,
            "primary_technicals": primary_tf,
            "htf_trend": htf.get("trend"),
            "option_chain_summary": {k: v for k, v in oc_deep.items() if k not in ("best_ce_contract", "best_pe_contract")},
            "global_macro": global_ctx,
            "fii_dii": fii_ctx,
            "vix_risk": vix_risk,
            "quant_strategy_candidate": strat,
            "setup_score_100": scoring["overall_setup_score"],
        }
        ai_res = await self._run_four_ai_agents(db, user, snapshot_for_ai)

        # Decision Rules (Section 5)
        setup_score = scoring["overall_setup_score"]
        dq_score = scoring["sub_scores"]["data_quality_score"]
        contract = oc_deep.get("best_ce_contract") if target_dir == "BUY_CE" else (oc_deep.get("best_pe_contract") if target_dir == "BUY_PE" else None)

        rejection_reasons: List[str] = []
        if not session["is_open"] or not stage_info["live_entries_allowed"]:
            rejection_reasons.append(f"Outside live entry window ({stage_info['stage']}).")
        if dq_score < 40.0:
            rejection_reasons.append(f"Data quality too low ({dq_score}/100).")
        if target_dir == "NO_TRADE":
            rejection_reasons.append(strat["reason"])
        if setup_score < 55.0:
            rejection_reasons.append(f"Setup score {setup_score}/100 below 55.0 threshold.")
        if vix_risk["event_risk_level"] == "HIGH":
            rejection_reasons.append(f"Major event risk active: {vix_risk['major_event']}.")

        # AI consensus gate (when AI agents are configured)
        ai_dir = ai_res["consensus_direction"]
        if ai_res["enabled_count"] > 0:
            if ai_dir == "NO_TRADE":
                rejection_reasons.append(f"4-AI consensus not reached ({ai_res['agreement_count']}/{ai_res['enabled_count']}).")
            elif ai_dir.startswith("CONDITIONAL_") and not allow_three_of_four:
                rejection_reasons.append("3/4 AI agreement rejected (4/4 unanimous required).")
            elif ai_dir.replace("CONDITIONAL_", "") != target_dir:
                rejection_reasons.append(f"AI consensus ({ai_dir}) conflicts with quantitative signal ({target_dir}).")

        if rejection_reasons:
            final_decision = "NO TRADE"
            risk_note = " | ".join(rejection_reasons)
        else:
            final_decision = "BUY CE" if target_dir == "BUY_CE" else "BUY PE"
            risk_note = f"Validated {strat['strategy']} setup. Setup Score: {setup_score}/100."

        step = meta["strike_step"]
        strike = float(contract["strike"]) if contract else float(round(spot / step) * step)
        opt_premium = float(contract["ltp"]) if contract else None
        atr = max(float(primary_tf.get("atr_14") or (spot * 0.002)), spot * 0.0015)
        rr = 1.8 if style == "SCALPING" else (2.2 if style == "INTRADAY" else 2.8)

        # Calculate SL & Targets from option premium when live contract is available, else spot-derived
        if opt_premium and opt_premium > 0:
            delta = max(0.3, abs(float((contract.get("greeks") or {}).get("delta") or 0.5)))
            prem_atr = max(opt_premium * 0.12, atr * delta * 0.8)
            sl = round(max(1.0, opt_premium - prem_atr), 2)
            t1 = round(opt_premium + prem_atr * 1.5, 2)
            t2 = round(opt_premium + prem_atr * rr, 2)
            t3 = round(opt_premium + prem_atr * (rr + 0.8), 2)
            entry_range = f"{round(opt_premium * 0.99, 2)} - {round(opt_premium * 1.01, 2)}"
        else:
            sl = round(spot - atr * 1.4, 2) if target_dir == "BUY_CE" else round(spot + atr * 1.4, 2)
            t1 = round(spot + atr * 1.4 * rr, 2) if target_dir == "BUY_CE" else round(spot - atr * 1.4 * rr, 2)
            t2 = round(spot + atr * 2.2 * rr, 2) if target_dir == "BUY_CE" else round(spot - atr * 2.2 * rr, 2)
            t3 = round(spot + atr * 3.0 * rr, 2) if target_dir == "BUY_CE" else round(spot - atr * 3.0 * rr, 2)
            entry_range = f"{round(spot * 0.999, 2)} - {round(spot * 1.001, 2)}"

        return {
            "index": meta["name"],
            "index_key": meta["key"],
            "exchange": meta["exchange"],
            "expiry": oc.get("selected_expiry") or "UNAVAILABLE",
            "strike_price": strike,
            "option_type": "CE" if final_decision == "BUY CE" else ("PE" if final_decision == "BUY PE" else "NONE"),
            "decision": final_decision,
            "trading_style": style,
            "timeframe": timeframe,
            "stage": stage_info,
            "strategy_name": strat["strategy"],
            "spot_price": spot,
            "option_premium": opt_premium,
            "entry_range": entry_range,
            "stop_loss": sl,
            "target_1": t1,
            "target_2": t2,
            "target_3": t3,
            "risk_reward_ratio": rr,
            "expected_holding_duration": "5-15 mins" if style == "SCALPING" else ("15-90 mins" if style == "INTRADAY" else "1-3 sessions"),
            "suggested_lots": 1,
            "lot_size": meta["lot_size"],
            "market_direction": primary_tf.get("trend", "NEUTRAL"),
            "confidence": round(setup_score, 1),
            "setup_score": scoring["overall_setup_score"],
            "score_breakdown": scoring["breakdown"],
            "sub_scores": scoring["sub_scores"],
            "liquidity_score": contract.get("liquidity_score") if contract else 0.0,
            "greeks_iv": {"iv": contract.get("iv"), **(contract.get("greeks") or {})} if contract else {"status": "DATA UNAVAILABLE"},
            "technical_explanation": strat["reason"],
            "option_chain_explanation": oc_deep.get("interpretation"),
            "risk_assessment": risk_note,
            "ai_consensus": ai_res["consensus_direction"],
            "ai_opinions": ai_res["opinions"],
            "previous_session": prev_session,
            "global_context": global_ctx,
            "fii_dii": fii_ctx,
            "vix_risk": vix_risk,
            "invalidation_conditions": f"Spot crossing SL ({sl}) or breaking VWAP ({primary_tf.get('vwap')}).",
            "exit_conditions": "Exit on SL, Target 1/2/3 trail, or VWAP/OI reversal.",
            "data_status": session["status_label"],
            "signal_validity": "15 mins" if style == "SCALPING" else "Intraday Session",
            "generated_at": datetime.now(IST).isoformat(),
        }

    async def rank_indian_opportunities(
        self,
        timeframe: str = "5m",
        db: Optional[Session] = None,
        user: Optional[User] = None,
    ) -> Dict[str, Any]:
        """Section 7: Rank Top 5 valid CE/PE/Scalping/Intraday/R:R/Momentum opportunities (never pad with fake signals)."""
        tasks = [self.analyze_index_signal(k, timeframe=timeframe, style="SCALPING", db=db, user=user) for k in INDIAN_INDICES.keys()]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        valid = [r for r in results if isinstance(r, dict) and r.get("decision") in ("BUY CE", "BUY PE")]
        valid.sort(key=lambda x: (x.get("setup_score", 0), x.get("liquidity_score", 0)), reverse=True)

        return {
            "generated_at": datetime.now(IST).isoformat(),
            "total_valid": len(valid),
            "top_buy_ce": [x for x in valid if x["decision"] == "BUY CE"][:5],
            "top_buy_pe": [x for x in valid if x["decision"] == "BUY PE"][:5],
            "top_scalping": [x for x in valid if x.get("trading_style") == "SCALPING"][:5],
            "top_intraday": [x for x in valid if x.get("trading_style") == "INTRADAY"][:5],
            "best_rr": sorted(valid, key=lambda x: x.get("risk_reward_ratio", 0), reverse=True)[:5],
            "highest_momentum": valid[:5],
        }

    async def reevaluate_indian_recommendations(self, db: Session, user_id: int) -> List[Dict[str, Any]]:
        """Section 8 & 9: Continuous re-evaluation with lifecycle status transitions & deduplicated notifications."""
        recent = (
            db.query(AIConsensus)
            .filter(
                AIConsensus.user_id == user_id,
                AIConsensus.market_type == "INDIAN",
                AIConsensus.final_decision.in_(["BUY CE", "BUY PE", "ACTIVE", "WATCHLIST", "ENTRY_CONFIRMED"]),
            )
            .order_by(AIConsensus.created_at.desc())
            .limit(10)
            .all()
        )
        updates = []
        for rec in recent:
            idx_key = rec.symbol.split()[0].upper() if rec.symbol else "NIFTY"
            if idx_key not in INDIAN_INDICES:
                idx_key = "NIFTY"
            try:
                q = await self.get_index_candles_and_quote(idx_key, interval=rec.timeframe or "5m", limit=40)
                spot = float(q.get("price") or 0.0)
                tech = self.compute_indian_technicals(q.get("candles") or [])
                vwap = float(tech.get("vwap") or spot)
            except Exception:
                continue

            new_status = rec.final_decision
            reason = "Conditions unchanged."
            if rec.final_decision == "BUY CE" and spot < vwap * 0.997:
                new_status = "TRADE_INVALIDATED"
                reason = f"Spot ({spot}) broke below VWAP ({vwap})."
            elif rec.final_decision == "BUY PE" and spot > vwap * 1.003:
                new_status = "TRADE_INVALIDATED"
                reason = f"Spot ({spot}) reclaimed above VWAP ({vwap})."

            if new_status != rec.final_decision:
                prev_status = rec.final_decision
                rec.final_decision = new_status
                rec.rejection_reason = reason
                db.commit()

                # Deduplicated notification check
                title = f"{rec.symbol}: {new_status}"
                already = (
                    db.query(Notification)
                    .filter(Notification.user_id == user_id, Notification.title == title)
                    .order_by(Notification.created_at.desc())
                    .first()
                )
                if not already or already.message != reason:
                    await NotificationService.notify(
                        db,
                        user_id,
                        "INDIAN_SIGNAL_STATUS_CHANGE",
                        title,
                        f"{prev_status} -> {new_status}: {reason}",
                        severity="WARNING" if "INVALIDATED" in new_status else "INFO",
                    )
                updates.append({"id": rec.id, "symbol": rec.symbol, "from": prev_status, "to": new_status, "reason": reason})
        return updates

    def backtest_indian_strategy(
        self,
        candles: List[Dict[str, Any]],
        index_key: str = "NIFTY",
        timeframe: str = "5m",
        initial_capital_inr: float = 100000.0,
        slippage_pct: float = 0.05,
        out_of_sample_split: float = 0.3,
    ) -> Dict[str, Any]:
        """Section 10: No-lookahead replay backtest with brokerage, STT, slippage, MFE/MAE & OOS split."""
        if len(candles) < 80:
            return {"status": "DATA UNAVAILABLE", "message": "At least 80 candles required for walk-forward backtest."}

        df = candles_to_dataframe(candles, closed_only=True)
        meta = INDIAN_INDICES.get(index_key.upper(), INDIAN_INDICES["NIFTY"])
        lot_size = meta["lot_size"]
        split_idx = int(len(df) * (1.0 - out_of_sample_split))

        trades = []
        capital = initial_capital_inr
        i = 55
        while i < len(df) - 5:
            window = df.iloc[: i + 1]
            ind = compute_indicators(window)
            c = float(window["close"].iloc[-1])
            atr = max(float(ind.get("atr_14") or (c * 0.002)), c * 0.001)
            signal = None
            if ind["ema_9"] > ind["ema_21"] > ind["ema_50"] and 52 <= ind["rsi_14"] <= 72 and ind["macd_hist"] > 0:
                signal = "BUY_CE"
            elif ind["ema_9"] < ind["ema_21"] < ind["ema_50"] and 28 <= ind["rsi_14"] <= 48 and ind["macd_hist"] < 0:
                signal = "BUY_PE"

            if not signal:
                i += 1
                continue

            entry_px = c * (1.0 + slippage_pct / 100.0) if signal == "BUY_CE" else c * (1.0 - slippage_pct / 100.0)
            sl_dist = atr * 1.4
            tp_dist = atr * 2.5
            mfe, mae = 0.0, 0.0
            exit_px = entry_px
            outcome = "TIME_EXIT"

            for j in range(i + 1, min(i + 15, len(df))):
                hi, lo, cl = float(df["high"].iloc[j]), float(df["low"].iloc[j]), float(df["close"].iloc[j])
                fav = (hi - entry_px) if signal == "BUY_CE" else (entry_px - lo)
                adv = (entry_px - lo) if signal == "BUY_CE" else (hi - entry_px)
                mfe = max(mfe, fav)
                mae = max(mae, adv)
                if adv >= sl_dist:
                    exit_px = (entry_px - sl_dist) if signal == "BUY_CE" else (entry_px + sl_dist)
                    outcome = "STOP_LOSS"
                    i = j + 1
                    break
                if fav >= tp_dist:
                    exit_px = (entry_px + tp_dist) if signal == "BUY_CE" else (entry_px - tp_dist)
                    outcome = "TARGET_HIT"
                    i = j + 1
                    break
                exit_px = cl
            else:
                i += 15

            pts = (exit_px - entry_px) if signal == "BUY_CE" else (entry_px - exit_px)
            # Approximate option delta ~0.5 on index points
            gross_pnl = pts * 0.5 * lot_size
            charges = 40.0 + abs(entry_px * 0.02 * lot_size) * 0.0012
            net_pnl = round(gross_pnl - charges, 2)
            capital += net_pnl
            trades.append({
                "segment": "OUT_OF_SAMPLE" if i >= split_idx else "IN_SAMPLE",
                "signal": signal,
                "outcome": outcome,
                "net_pnl_inr": net_pnl,
                "mfe_pts": round(mfe, 2),
                "mae_pts": round(mae, 2),
            })

        wins = [t for t in trades if t["net_pnl_inr"] > 0]
        oos = [t for t in trades if t["segment"] == "OUT_OF_SAMPLE"]
        oos_wins = [t for t in oos if t["net_pnl_inr"] > 0]
        return {
            "index": meta["name"],
            "timeframe": timeframe,
            "total_trades": len(trades),
            "win_rate_pct": round(len(wins) / len(trades) * 100.0, 2) if trades else 0.0,
            "net_pnl_inr": round(capital - initial_capital_inr, 2),
            "final_capital_inr": round(capital, 2),
            "out_of_sample_trades": len(oos),
            "out_of_sample_win_rate_pct": round(len(oos_wins) / len(oos) * 100.0, 2) if oos else 0.0,
            "avg_mfe_pts": round(sum(t["mfe_pts"] for t in trades) / len(trades), 2) if trades else 0.0,
            "avg_mae_pts": round(sum(t["mae_pts"] for t in trades) / len(trades), 2) if trades else 0.0,
        }
