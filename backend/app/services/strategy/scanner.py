import asyncio
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.services.binance.client import BinanceSpotClient
from app.services.market.multi_asset import get_live_usdinr_rate
from app.services.strategy.indicators import candles_to_dataframe, compute_indicators

EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDP", "USDE", "EUR", "AEUR", "EURI", "XUSD", "USD1",
}

_TICKERS_CACHE: Dict[str, Any] = {"ts": 0.0, "tickers": []}

KNOWN_QUOTES = ("USDT", "FDUSD", "USDC", "BTC", "ETH", "BNB")


def _split_symbol(sym: str) -> tuple[str, str]:
    for q in KNOWN_QUOTES:
        if sym.endswith(q) and len(sym) > len(q):
            return sym[: -len(q)], q
    return sym, ""


class MarketScannerService:
    """
    2-Stage All-Market Scalping Scanner & Live Top Market Movers Engine.
    """

    async def _get_cached_tickers(self) -> List[Dict[str, Any]]:
        now = time.time()
        if now - _TICKERS_CACHE["ts"] < 15.0 and _TICKERS_CACHE["tickers"]:
            return _TICKERS_CACHE["tickers"]

        client = BinanceSpotClient(testnet=False, timeout=12.0)
        tickers = await client.get_all_24hr_tickers()
        _TICKERS_CACHE["ts"] = now
        _TICKERS_CACHE["tickers"] = tickers
        return tickers

    async def get_market_movers(
        self,
        quote: str = "USDT",
        search: str = "",
        sort_by: str = "pct_change",
        timeframe: str = "1m",
    ) -> Dict[str, Any]:
        client = BinanceSpotClient(testnet=False, timeout=8.0)
        tickers, usdinr_rate = await asyncio.gather(
            self._get_cached_tickers(),
            get_live_usdinr_rate(),
        )

        q_filter = quote.strip().upper()
        s_filter = search.strip().upper()

        eligible: List[Dict[str, Any]] = []
        min_q_vol = 1_000_000.0 if q_filter in ("USDT", "") else 10.0

        for t in tickers:
            sym = t.get("symbol", "")
            base_asset, quote_asset = _split_symbol(sym)
            if not quote_asset or base_asset in EXCLUDED_BASES:
                continue
            if base_asset.endswith(("UP", "DOWN", "BULL", "BEAR")):
                continue
            if q_filter and q_filter != "ALL" and quote_asset != q_filter:
                continue
            if s_filter and (s_filter not in sym and s_filter not in base_asset):
                continue

            price = float(t.get("lastPrice", 0.0))
            high_24h = float(t.get("highPrice", 0.0))
            low_24h = float(t.get("lowPrice", 0.0))
            q_vol = float(t.get("quoteVolume", 0.0))
            vol = float(t.get("volume", 0.0))
            pct_24h = float(t.get("priceChangePercent", 0.0))
            px_chg_24h = float(t.get("priceChange", 0.0))
            trades_count = int(t.get("count", 0))

            if price <= 0 or low_24h <= 0 or q_vol < min_q_vol or trades_count < 500:
                continue

            range_pct = ((high_24h - low_24h) / low_24h) * 100.0
            if range_pct > 120.0 and trades_count < 5000:
                continue

            liquidity_score = round(min(q_vol / 10_000_000.0, 10.0) * 6.0 + min(trades_count / 50_000.0, 10.0) * 4.0, 2)
            fluctuation_score = round(min(range_pct, 40.0) * (1.0 + min(q_vol / 50_000_000.0, 1.5)), 2)

            eligible.append(
                {
                    "symbol": sym,
                    "base_asset": base_asset,
                    "quote_asset": quote_asset,
                    "price": price,
                    "price_inr": round(price * usdinr_rate, 2) if quote_asset in ("USDT", "FDUSD", "USDC") else None,
                    "price_change_24h": px_chg_24h,
                    "change_24h_pct": round(pct_24h, 2),
                    "high_24h": high_24h,
                    "low_24h": low_24h,
                    "range_pct": round(range_pct, 2),
                    "volume": round(vol, 2),
                    "quote_volume": round(q_vol, 0),
                    "trades_count": trades_count,
                    "liquidity_score": liquidity_score,
                    "fluctuation_score": fluctuation_score,
                    "change_1m_pct": 0.0,
                    "change_5m_pct": 0.0,
                    "change_15m_pct": 0.0,
                    "volume_ratio": 1.0,
                    "atr_pct": 0.0,
                }
            )

        gainers = sorted([x for x in eligible if x["change_24h_pct"] > 0], key=lambda x: x["change_24h_pct"], reverse=True)[:5]
        losers = sorted([x for x in eligible if x["change_24h_pct"] < 0], key=lambda x: x["change_24h_pct"])[:5]
        fluctuation = sorted(eligible, key=lambda x: x["fluctuation_score"], reverse=True)[:5]
        high_vol = sorted(eligible, key=lambda x: x["quote_volume"], reverse=True)[:5]

        # Enrich top unique symbols with real 1m / 5m / 15m changes & volatility in parallel with scalping scan
        unique_syms = {x["symbol"]: x for grp in (gainers, losers, fluctuation, high_vol) for x in grp}

        async def _enrich(sym: str) -> None:
            try:
                klines = await client.get_klines(sym, interval="1m", limit=25)
                if len(klines) < 16:
                    return
                last_close = klines[-1]["close"]
                c_1m = klines[-2]["close"]
                c_5m = klines[-6]["close"]
                c_15m = klines[-16]["close"]
                vols = [k["volume"] for k in klines[:-1]]
                avg_vol = sum(vols) / len(vols) if vols else 1.0
                vol_ratio = round(klines[-1]["volume"] / avg_vol, 2) if avg_vol > 0 else 1.0
                ranges = [((k["high"] - k["low"]) / k["low"] * 100.0) for k in klines[-14:] if k["low"] > 0]
                atr_pct = round(sum(ranges) / len(ranges), 3) if ranges else 0.0
                row = unique_syms[sym]
                row["change_1m_pct"] = round(((last_close - c_1m) / c_1m) * 100.0, 3) if c_1m > 0 else 0.0
                row["change_5m_pct"] = round(((last_close - c_5m) / c_5m) * 100.0, 3) if c_5m > 0 else 0.0
                row["change_15m_pct"] = round(((last_close - c_15m) / c_15m) * 100.0, 3) if c_15m > 0 else 0.0
                row["volume_ratio"] = vol_ratio
                row["atr_pct"] = atr_pct
            except Exception:
                pass

        scalp_task = asyncio.create_task(
            self.scan_top_scalping_candidates(top_n=5, quote=q_filter if q_filter != "ALL" else "USDT", search=s_filter)
        )
        enrich_task = asyncio.gather(*(_enrich(s) for s in list(unique_syms.keys())[:15]))
        try:
            scalping, _ = await asyncio.wait_for(asyncio.gather(scalp_task, enrich_task), timeout=8.0)
        except asyncio.TimeoutError:
            scalping = []

        sort_key_map = {
            "pct_change": lambda x: abs(x["change_24h_pct"]),
            "price_change": lambda x: abs(x["price_change_24h"]),
            "volatility": lambda x: x["range_pct"],
            "volume": lambda x: x["quote_volume"],
            "liquidity": lambda x: x["liquidity_score"],
            "1m_change": lambda x: abs(x["change_1m_pct"]),
            "5m_change": lambda x: abs(x["change_5m_pct"]),
        }
        sk = sort_key_map.get(sort_by)
        if sk and sort_by != "pct_change":
            gainers = sorted(gainers, key=sk, reverse=True)
            losers = sorted(losers, key=sk, reverse=True)
            fluctuation = sorted(fluctuation, key=sk, reverse=True)
            high_vol = sorted(high_vol, key=sk, reverse=True)

        return {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "usdinr_rate": usdinr_rate,
            "timeframe": timeframe,
            "top_gainers": gainers,
            "top_losers": losers,
            "high_fluctuation": fluctuation,
            "high_volume": high_vol,
            "scalping_opportunities": scalping,
        }

    async def scan_top_scalping_candidates(
        self,
        top_n: int = 8,
        quote: str = "USDT",
        search: str = "",
    ) -> List[Dict[str, Any]]:
        client = BinanceSpotClient(testnet=False, timeout=8.0)
        tickers = await self._get_cached_tickers()

        liquid = []
        for t in tickers:
            sym = t.get("symbol", "")
            base_asset, quote_asset = _split_symbol(sym)
            if quote_asset != quote or base_asset in EXCLUDED_BASES:
                continue
            if base_asset.endswith(("UP", "DOWN", "BULL", "BEAR")):
                continue
            if search and (search not in sym and search not in base_asset):
                continue
            q_vol = float(t.get("quoteVolume", 0.0))
            chg = abs(float(t.get("priceChangePercent", 0.0)))
            if q_vol < 5_000_000:
                continue
            if chg < 0.2 or chg > 40.0:
                continue
            pre_score = (min(q_vol / 50_000_000, 5.0) * 10.0) + min(chg, 15.0)
            liquid.append((pre_score, t))

        liquid.sort(key=lambda x: x[0], reverse=True)
        shortlist = [item[1] for item in liquid[:8]]

        async def _eval_one(ticker: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            sym = ticker["symbol"]
            try:
                klines = await client.get_klines(sym, interval="1m", limit=70)
                df = candles_to_dataframe(klines, closed_only=True)
                if len(df) < 55:
                    return None
                ind = compute_indicators(df)
                score = 0
                bias = "SIDEWAYS"

                ema_bull = ind["ema_9"] > ind["ema_21"] > ind["ema_50"]
                ema_bear = ind["ema_9"] < ind["ema_21"] < ind["ema_50"]
                if ema_bull:
                    score += 35
                    bias = "BULLISH_SCALP"
                elif ema_bear:
                    score += 20
                    bias = "BEARISH_SCALP"

                if 48.0 <= ind["rsi_14"] <= 68.0:
                    score += 25
                elif 32.0 <= ind["rsi_14"] <= 52.0:
                    score += 15

                if ind["macd_line"] > ind["macd_signal"] and ind["macd_hist"] > 0:
                    score += 20
                if ind["volume_ratio"] >= 1.1:
                    score += 15
                if 0.04 <= ind["atr_pct"] <= 2.5:
                    score += 10

                price = float(ticker["lastPrice"])
                atr = ind["atr_14"] or (price * 0.003)
                sl_dist = max(atr * 1.5, price * 0.0025)
                potential_sl = round(price - sl_dist, 6) if bias == "BULLISH_SCALP" else round(price + sl_dist, 6)
                potential_tp = round(price + (sl_dist * 2.0), 6) if bias == "BULLISH_SCALP" else round(price - (sl_dist * 2.0), 6)

                return {
                    "symbol": sym,
                    "price": price,
                    "change_24h_pct": round(float(ticker["priceChangePercent"]), 2),
                    "volume_24h_usdt": round(float(ticker["quoteVolume"]), 0),
                    "quote_volume": round(float(ticker["quoteVolume"]), 0),
                    "rsi_14": ind["rsi_14"],
                    "volume_ratio": ind["volume_ratio"],
                    "atr_pct": ind["atr_pct"],
                    "setup_bias": bias,
                    "potential_entry": price,
                    "potential_sl": potential_sl,
                    "potential_tp": potential_tp,
                    "rr_ratio": 2.0,
                    "score": score,
                }
            except Exception:
                return None

        evaluated = await asyncio.gather(*(_eval_one(t) for t in shortlist))
        ranked = [r for r in evaluated if r is not None]
        ranked.sort(key=lambda x: x["score"], reverse=True)
        return ranked[:top_n]
