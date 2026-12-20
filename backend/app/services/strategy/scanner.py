import asyncio
from typing import Any, Dict, List

from app.services.binance.client import BinanceSpotClient
from app.services.strategy.indicators import candles_to_dataframe, compute_indicators

EXCLUDED_BASES = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDP", "USDE", "EUR", "AEUR", "EURI", "XUSD", "USD1",
}


class MarketScannerService:
    """
    2-Stage All-Market Scalping Scanner:
    Stage 1: Filters all Binance USDT Spot pairs by liquidity & momentum, then ranks closed-candle technical setups.
    Stage 2: Passes only the top candidates to the enabled AI(s) & Risk Engine.
    """

    async def scan_top_scalping_candidates(self, top_n: int = 8) -> List[Dict[str, Any]]:
        client = BinanceSpotClient(testnet=False)
        spot_symbols, tickers = await asyncio.gather(
            client.get_all_spot_symbols(quote_asset="USDT"),
            client.get_all_24hr_tickers(),
        )
        valid_set = {
            s["symbol"]
            for s in spot_symbols
            if s["base_asset"] not in EXCLUDED_BASES
            and not s["base_asset"].endswith(("UP", "DOWN", "BULL", "BEAR"))
        }

        liquid = []
        for t in tickers:
            sym = t.get("symbol", "")
            if sym not in valid_set:
                continue
            q_vol = float(t.get("quoteVolume", 0.0))
            chg = abs(float(t.get("priceChangePercent", 0.0)))
            if q_vol < 5_000_000:  # >= $5M 24h volume for tight Spot scalping spreads
                continue
            if chg < 0.3 or chg > 35.0:
                continue
            # Pre-score by liquidity + intraday movement
            pre_score = (min(q_vol / 50_000_000, 5.0) * 10.0) + min(chg, 15.0)
            liquid.append((pre_score, t))

        liquid.sort(key=lambda x: x[0], reverse=True)
        shortlist = [item[1] for item in liquid[:12]]

        async def _eval_one(ticker: Dict[str, Any]) -> Dict[str, Any] | None:
            sym = ticker["symbol"]
            try:
                klines = await client.get_klines(sym, interval="1m", limit=70)
                df = candles_to_dataframe(klines, closed_only=True)
                if len(df) < 55:
                    return None
                ind = compute_indicators(df)
                score = 0
                bias = "NEUTRAL"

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

                return {
                    "symbol": sym,
                    "price": float(ticker["lastPrice"]),
                    "change_24h_pct": float(ticker["priceChangePercent"]),
                    "volume_24h_usdt": round(float(ticker["quoteVolume"]), 0),
                    "rsi_14": ind["rsi_14"],
                    "volume_ratio": ind["volume_ratio"],
                    "atr_pct": ind["atr_pct"],
                    "setup_bias": bias,
                    "score": score,
                }
            except Exception:
                return None

        evaluated = await asyncio.gather(*(_eval_one(t) for t in shortlist))
        ranked = [r for r in evaluated if r is not None]
        ranked.sort(key=lambda x: x["score"], reverse=True)
        return ranked[:top_n]
