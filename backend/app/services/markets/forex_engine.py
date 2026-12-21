import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List
import httpx
import pandas as pd

from app.services.strategy.indicators import candles_to_dataframe, compute_indicators

FOREX_PAIRS: Dict[str, Dict[str, Any]] = {
    "EURUSD": {"symbol": "EURUSD", "display": "EUR/USD", "yahoo": "EURUSD=X", "pip": 0.0001, "spread_pips": 0.8},
    "GBPUSD": {"symbol": "GBPUSD", "display": "GBP/USD", "yahoo": "GBPUSD=X", "pip": 0.0001, "spread_pips": 1.1},
    "USDJPY": {"symbol": "USDJPY", "display": "USD/JPY", "yahoo": "USDJPY=X", "pip": 0.01, "spread_pips": 0.9},
    "USDCHF": {"symbol": "USDCHF", "display": "USD/CHF", "yahoo": "USDCHF=X", "pip": 0.0001, "spread_pips": 1.2},
    "AUDUSD": {"symbol": "AUDUSD", "display": "AUD/USD", "yahoo": "AUDUSD=X", "pip": 0.0001, "spread_pips": 1.0},
    "USDCAD": {"symbol": "USDCAD", "display": "USD/CAD", "yahoo": "USDCAD=X", "pip": 0.0001, "spread_pips": 1.2},
    "NZDUSD": {"symbol": "NZDUSD", "display": "NZD/USD", "yahoo": "NZDUSD=X", "pip": 0.0001, "spread_pips": 1.4},
}


def get_forex_session() -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    wd = now.weekday()
    hr = now.hour
    # FX market closed Sat & Sun until 22:00 UTC
    if wd == 5 or (wd == 6 and hr < 22) or (wd == 4 and hr >= 22):
        return {"is_open": False, "status": "CLOSED (WEEKEND)", "session": "Weekend Closed"}
    sessions = []
    if 0 <= hr < 9:
        sessions.append("Tokyo")
    if 7 <= hr < 16:
        sessions.append("London")
    if 12 <= hr < 21:
        sessions.append("New York")
    if 21 <= hr or hr < 6:
        sessions.append("Sydney")
    return {
        "is_open": True,
        "status": "LIVE",
        "session": " + ".join(sessions) if sessions else "Interbank",
    }


class ForexMarketEngine:
    """Dedicated Forex market data, technicals, and quantitative AI signal engine."""

    async def get_pair_data(self, pair_key: str, interval: str = "5m", limit: int = 120) -> Dict[str, Any]:
        key = pair_key.replace("/", "").upper()
        meta = FOREX_PAIRS.get(key)
        if not meta:
            raise ValueError(f"Unsupported Forex pair: {pair_key}")

        yf_map = {"1m": ("1m", "1d", 60_000), "5m": ("5m", "5d", 300_000), "15m": ("15m", "5d", 900_000), "1h": ("60m", "1mo", 3_600_000)}
        yf_int, yf_rng, step_ms = yf_map.get(interval, ("5m", "5d", 300_000))
        async with httpx.AsyncClient(timeout=8.0) as client:
            r = await client.get(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{meta['yahoo']}",
                params={"interval": yf_int, "range": yf_rng},
                headers={"User-Agent": "Mozilla/5.0"},
            )
            if r.status_code >= 400:
                raise RuntimeError(f"FX feed HTTP {r.status_code}")
            res = (r.json().get("chart") or {}).get("result")
            if not res:
                raise RuntimeError(f"No FX data for {key}")
            chart = res[0]

        ts_list = chart.get("timestamp") or []
        q = ((chart.get("indicators") or {}).get("quote") or [{}])[0]
        candles = []
        for ts, o, h, l, c, v in zip(ts_list, q.get("open") or [], q.get("high") or [], q.get("low") or [], q.get("close") or [], q.get("volume") or []):
            if o is None or h is None or l is None or c is None:
                continue
            oms = int(ts) * 1000
            candles.append({
                "open_time": oms,
                "open": float(o),
                "high": float(h),
                "low": float(l),
                "close": float(c),
                "volume": float(v) if v else 1.0,
                "close_time": oms + step_ms - 1,
            })

        c_meta = chart.get("meta") or {}
        price = float(c_meta.get("regularMarketPrice") or (candles[-1]["close"] if candles else 0.0))
        prev = float(c_meta.get("chartPreviousClose") or c_meta.get("previousClose") or price or 1.0)
        spread = meta["spread_pips"] * meta["pip"]
        session = get_forex_session()

        return {
            "symbol": meta["symbol"],
            "display": meta["display"],
            "price": round(price, 5 if meta["pip"] < 0.01 else 3),
            "bid": round(price - spread / 2.0, 5 if meta["pip"] < 0.01 else 3),
            "ask": round(price + spread / 2.0, 5 if meta["pip"] < 0.01 else 3),
            "spread_pips": meta["spread_pips"],
            "change_pct": round(((price - prev) / prev) * 100.0, 3) if prev > 0 else 0.0,
            "high_24h": float(c_meta.get("regularMarketDayHigh") or price),
            "low_24h": float(c_meta.get("regularMarketDayLow") or price),
            "session": session,
            "candles": candles[-limit:],
        }

    async def get_overview(self) -> Dict[str, Any]:
        tasks = [self.get_pair_data(k, interval="5m", limit=20) for k in FOREX_PAIRS.keys()]
        res_list = await asyncio.gather(*tasks, return_exceptions=True)
        pairs = []
        for k, res in zip(FOREX_PAIRS.keys(), res_list):
            if isinstance(res, Exception):
                pairs.append({"symbol": k, "display": FOREX_PAIRS[k]["display"], "price": None, "status": "DATA UNAVAILABLE"})
            else:
                pairs.append({k2: v2 for k2, v2 in res.items() if k2 != "candles"})
        return {"market": "FOREX", "session": get_forex_session(), "pairs": pairs}

    async def analyze_pair(self, pair_key: str, timeframe: str = "5m") -> Dict[str, Any]:
        data = await self.get_pair_data(pair_key, interval=timeframe, limit=120)
        df = candles_to_dataframe(data["candles"], closed_only=True)
        if len(df) < 55:
            return {"symbol": data["display"], "decision": "NO TRADE", "confidence": 0, "analysis": "Insufficient candles."}
        ind = compute_indicators(df)
        session = data["session"]

        bull, bear = 0, 0
        notes = []
        if ind["ema_9"] > ind["ema_21"] > ind["ema_50"]:
            bull += 35
            notes.append("Bullish EMA trend (9 > 21 > 50)")
        elif ind["ema_9"] < ind["ema_21"] < ind["ema_50"]:
            bear += 35
            notes.append("Bearish EMA trend (9 < 21 < 50)")

        if 50 <= ind["rsi_14"] <= 70:
            bull += 25
        elif 30 <= ind["rsi_14"] <= 50:
            bear += 25

        if ind["macd_hist"] > 0:
            bull += 20
        elif ind["macd_hist"] < 0:
            bear += 20

        if session["is_open"]:
            bull += 10
            bear += 10

        px = data["price"]
        atr = max(ind["atr_14"], px * 0.0008)
        if not session["is_open"]:
            dec = "NO TRADE"
            conf = max(bull, bear)
            notes.append("FX market closed for weekend.")
        elif bull >= 65 and bull - bear >= 20:
            dec = "BUY"
            conf = min(90, bull)
        elif bear >= 65 and bear - bull >= 20:
            dec = "SELL"
            conf = min(90, bear)
        else:
            dec = "NO TRADE"
            conf = max(bull, bear)
            notes.append("Conflicting FX momentum.")

        sl = round(px - atr * 1.5, 5) if dec == "BUY" else round(px + atr * 1.5, 5)
        t1 = round(px + atr * 2.2, 5) if dec == "BUY" else round(px - atr * 2.2, 5)
        t2 = round(px + atr * 3.5, 5) if dec == "BUY" else round(px - atr * 3.5, 5)

        return {
            "symbol": data["display"],
            "pair_key": data["symbol"],
            "direction": dec,
            "entry_price": px,
            "stop_loss": sl,
            "target_1": t1,
            "target_2": t2,
            "risk_reward": 1.8,
            "confidence": conf,
            "trading_session": session["session"],
            "market_analysis": "; ".join(notes) or "Mixed FX session conditions.",
            "signal_validity": "15 mins",
            "indicators": ind,
        }
