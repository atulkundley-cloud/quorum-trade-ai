from typing import Any, Dict, List, Optional
import time
import httpx

from app.services.binance.client import SymbolFilters

_USDINR_CACHE: Dict[str, Any] = {"ts": 0.0, "rate": 92.0}

COMMON_CRYPTO_ITEMS: List[Dict[str, Any]] = [
    {"symbol": "BTCUSDT", "base_asset": "BTC", "quote_asset": "USDT", "asset_class": "CRYPTO", "display_name": "Bitcoin"},
    {"symbol": "ETHUSDT", "base_asset": "ETH", "quote_asset": "USDT", "asset_class": "CRYPTO", "display_name": "Ethereum"},
    {"symbol": "SOLUSDT", "base_asset": "SOL", "quote_asset": "USDT", "asset_class": "CRYPTO", "display_name": "Solana"},
    {"symbol": "BNBUSDT", "base_asset": "BNB", "quote_asset": "USDT", "asset_class": "CRYPTO", "display_name": "BNB"},
    {"symbol": "XRPUSDT", "base_asset": "XRP", "quote_asset": "USDT", "asset_class": "CRYPTO", "display_name": "XRP"},
    {"symbol": "DOGEUSDT", "base_asset": "DOGE", "quote_asset": "USDT", "asset_class": "CRYPTO", "display_name": "Dogecoin"},
    {"symbol": "PAXGUSDT", "base_asset": "PAXG", "quote_asset": "USDT", "asset_class": "CRYPTO", "display_name": "PAX Gold (24/7 Spot)"},
]


async def get_live_usdinr_rate() -> float:
    """Fetch live USD/INR exchange rate (cached 5 minutes)."""
    now = time.time()
    if now - _USDINR_CACHE["ts"] < 300.0:
        return float(_USDINR_CACHE["rate"])
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                "https://query1.finance.yahoo.com/v8/finance/chart/USDINR=X",
                params={"interval": "1d", "range": "1d"},
                headers={"User-Agent": "Mozilla/5.0"},
            )
            if resp.status_code == 200:
                price = float(resp.json()["chart"]["result"][0]["meta"]["regularMarketPrice"])
                if price > 10.0:
                    _USDINR_CACHE["rate"] = round(price, 4)
                    _USDINR_CACHE["ts"] = now
    except Exception:
        pass
    return float(_USDINR_CACHE["rate"])

MULTI_ASSET_CATALOG: Dict[str, Dict[str, Any]] = {
    # --- Forex ---
    "EURUSD": {
        "symbol": "EURUSD",
        "yahoo_symbol": "EURUSD=X",
        "base_asset": "EUR",
        "quote_asset": "USD",
        "asset_class": "FOREX",
        "display_name": "Euro / US Dollar",
        "tick_size": 0.00001,
        "step_size": 0.01,
        "min_qty": 0.01,
        "min_notional": 5.0,
    },
    "GBPUSD": {
        "symbol": "GBPUSD",
        "yahoo_symbol": "GBPUSD=X",
        "base_asset": "GBP",
        "quote_asset": "USD",
        "asset_class": "FOREX",
        "display_name": "British Pound / US Dollar",
        "tick_size": 0.00001,
        "step_size": 0.01,
        "min_qty": 0.01,
        "min_notional": 5.0,
    },
    "USDJPY": {
        "symbol": "USDJPY",
        "yahoo_symbol": "USDJPY=X",
        "base_asset": "USD",
        "quote_asset": "JPY",
        "asset_class": "FOREX",
        "display_name": "US Dollar / Japanese Yen",
        "tick_size": 0.001,
        "step_size": 0.01,
        "min_qty": 0.01,
        "min_notional": 5.0,
    },
    "USDINR": {
        "symbol": "USDINR",
        "yahoo_symbol": "USDINR=X",
        "base_asset": "USD",
        "quote_asset": "INR",
        "asset_class": "FOREX",
        "display_name": "US Dollar / Indian Rupee",
        "tick_size": 0.001,
        "step_size": 0.01,
        "min_qty": 0.01,
        "min_notional": 5.0,
    },
    "AUDUSD": {
        "symbol": "AUDUSD",
        "yahoo_symbol": "AUDUSD=X",
        "base_asset": "AUD",
        "quote_asset": "USD",
        "asset_class": "FOREX",
        "display_name": "Australian Dollar / US Dollar",
        "tick_size": 0.00001,
        "step_size": 0.01,
        "min_qty": 0.01,
        "min_notional": 5.0,
    },
    "USDCAD": {
        "symbol": "USDCAD",
        "yahoo_symbol": "USDCAD=X",
        "base_asset": "USD",
        "quote_asset": "CAD",
        "asset_class": "FOREX",
        "display_name": "US Dollar / Canadian Dollar",
        "tick_size": 0.00001,
        "step_size": 0.01,
        "min_qty": 0.01,
        "min_notional": 5.0,
    },
    # --- Commodities ---
    "XAUUSD": {
        "symbol": "XAUUSD",
        "yahoo_symbol": "GC=F",
        "base_asset": "XAU",
        "quote_asset": "USD",
        "asset_class": "COMMODITY",
        "display_name": "Gold (XAU/USD)",
        "tick_size": 0.01,
        "step_size": 0.001,
        "min_qty": 0.001,
        "min_notional": 5.0,
    },
    "XAGUSD": {
        "symbol": "XAGUSD",
        "yahoo_symbol": "SI=F",
        "base_asset": "XAG",
        "quote_asset": "USD",
        "asset_class": "COMMODITY",
        "display_name": "Silver (XAG/USD)",
        "tick_size": 0.001,
        "step_size": 0.01,
        "min_qty": 0.01,
        "min_notional": 5.0,
    },
    "WTIUSD": {
        "symbol": "WTIUSD",
        "yahoo_symbol": "CL=F",
        "base_asset": "WTI",
        "quote_asset": "USD",
        "asset_class": "COMMODITY",
        "display_name": "Crude Oil WTI",
        "tick_size": 0.01,
        "step_size": 0.01,
        "min_qty": 0.01,
        "min_notional": 5.0,
    },
    "NATGAS": {
        "symbol": "NATGAS",
        "yahoo_symbol": "NG=F",
        "base_asset": "NATGAS",
        "quote_asset": "USD",
        "asset_class": "COMMODITY",
        "display_name": "Natural Gas",
        "tick_size": 0.001,
        "step_size": 0.1,
        "min_qty": 0.1,
        "min_notional": 5.0,
    },
}

_INTERVAL_MAP = {
    "1m": ("1m", "1d", 60_000),
    "3m": ("5m", "1d", 180_000),
    "5m": ("5m", "5d", 300_000),
    "15m": ("15m", "5d", 900_000),
    "1h": ("1h", "1mo", 3_600_000),
}


def is_multi_asset_symbol(symbol: str) -> bool:
    return symbol.strip().upper() in MULTI_ASSET_CATALOG


def get_asset_meta(symbol: str) -> Optional[Dict[str, Any]]:
    return MULTI_ASSET_CATALOG.get(symbol.strip().upper())


def list_multi_asset_symbols(
    asset_class: Optional[str] = None,
    search: Optional[str] = None,
) -> List[Dict[str, Any]]:
    items = list(MULTI_ASSET_CATALOG.values())
    if asset_class:
        ac = asset_class.strip().upper()
        if ac in ("FOREX", "COMMODITY"):
            items = [x for x in items if x["asset_class"] == ac]
    if search:
        q = search.strip().upper()
        items = [
            x
            for x in items
            if q in x["symbol"] or q in x["base_asset"] or q in x["display_name"].upper()
        ]
    return [
        {
            "symbol": x["symbol"],
            "base_asset": x["base_asset"],
            "quote_asset": x["quote_asset"],
            "asset_class": x["asset_class"],
            "display_name": x["display_name"],
        }
        for x in items
    ]


class MultiAssetMarketClient:
    """Live Forex & Commodity market data client via Yahoo Finance public chart endpoint."""

    def __init__(self, timeout: float = 8.0) -> None:
        self.timeout = timeout

    async def _fetch_chart(self, symbol: str, interval: str = "1m") -> Dict[str, Any]:
        meta = get_asset_meta(symbol)
        if not meta:
            raise ValueError(f"Unsupported Forex/Commodity symbol: {symbol}")
        yf_interval, yf_range, _ = _INTERVAL_MAP.get(interval, ("1m", "1d", 60_000))
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{meta['yahoo_symbol']}"
        headers = {"User-Agent": "Mozilla/5.0"}
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(
                url,
                params={"interval": yf_interval, "range": yf_range},
                headers=headers,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Market feed HTTP {resp.status_code} for {symbol}")
            data = resp.json()
            result = (data.get("chart") or {}).get("result")
            if not result:
                raise RuntimeError(f"No chart data returned for {symbol}")
            return result[0]

    async def get_market_bundle(self, symbol: str, interval: str = "1m", limit: int = 120) -> Dict[str, Any]:
        chart = await self._fetch_chart(symbol, interval=interval)
        _, _, step_ms = _INTERVAL_MAP.get(interval, ("1m", "1d", 60_000))
        timestamps = chart.get("timestamp") or []
        quote = ((chart.get("indicators") or {}).get("quote") or [{}])[0]
        opens = quote.get("open") or []
        highs = quote.get("high") or []
        lows = quote.get("low") or []
        closes = quote.get("close") or []
        volumes = quote.get("volume") or []

        candles: List[Dict[str, Any]] = []
        for ts, o, h, l, c, v in zip(timestamps, opens, highs, lows, closes, volumes):
            if o is None or h is None or l is None or c is None:
                continue
            open_ms = int(ts) * 1000
            vol = float(v) if v is not None and v > 0 else 1.0
            candles.append(
                {
                    "open_time": open_ms,
                    "open": float(o),
                    "high": float(h),
                    "low": float(l),
                    "close": float(c),
                    "volume": vol,
                    "close_time": open_ms + step_ms - 1,
                }
            )
        meta = chart.get("meta") or {}
        price = float(meta.get("regularMarketPrice") or (candles[-1]["close"] if candles else 0.0))
        prev_close = float(meta.get("chartPreviousClose") or meta.get("previousClose") or price or 1.0)
        change_pct = ((price - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0
        return {
            "candles": candles[-limit:],
            "ticker": {
                "price": price,
                "price_change_pct": round(change_pct, 3),
                "high_24h": float(meta.get("regularMarketDayHigh") or price),
                "low_24h": float(meta.get("regularMarketDayLow") or price),
                "volume_24h": float(meta.get("regularMarketVolume") or 0.0),
            },
        }

    async def get_klines(self, symbol: str, interval: str = "1m", limit: int = 120) -> List[Dict[str, Any]]:
        chart = await self._fetch_chart(symbol, interval=interval)
        _, _, step_ms = _INTERVAL_MAP.get(interval, ("1m", "1d", 60_000))
        timestamps = chart.get("timestamp") or []
        quote = ((chart.get("indicators") or {}).get("quote") or [{}])[0]
        opens = quote.get("open") or []
        highs = quote.get("high") or []
        lows = quote.get("low") or []
        closes = quote.get("close") or []
        volumes = quote.get("volume") or []

        candles: List[Dict[str, Any]] = []
        for ts, o, h, l, c, v in zip(timestamps, opens, highs, lows, closes, volumes):
            if o is None or h is None or l is None or c is None:
                continue
            open_ms = int(ts) * 1000
            vol = float(v) if v is not None and v > 0 else 1.0
            candles.append(
                {
                    "open_time": open_ms,
                    "open": float(o),
                    "high": float(h),
                    "low": float(l),
                    "close": float(c),
                    "volume": vol,
                    "close_time": open_ms + step_ms - 1,
                }
            )
        return candles[-limit:]

    async def get_ticker_summary(self, symbol: str) -> Dict[str, Any]:
        chart = await self._fetch_chart(symbol, interval="1m")
        meta = chart.get("meta") or {}
        price = float(meta.get("regularMarketPrice") or 0.0)
        prev_close = float(meta.get("chartPreviousClose") or meta.get("previousClose") or price or 1.0)
        change_pct = ((price - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0
        return {
            "price": price,
            "price_change_pct": round(change_pct, 3),
            "high_24h": float(meta.get("regularMarketDayHigh") or price),
            "low_24h": float(meta.get("regularMarketDayLow") or price),
            "volume_24h": float(meta.get("regularMarketVolume") or 0.0),
        }

    def get_symbol_filters(self, symbol: str) -> SymbolFilters:
        meta = get_asset_meta(symbol)
        if not meta:
            raise ValueError(f"Unsupported Forex/Commodity symbol: {symbol}")
        return SymbolFilters(
            symbol=meta["symbol"],
            base_asset=meta["base_asset"],
            quote_asset=meta["quote_asset"],
            status="TRADING",
            min_qty=meta["min_qty"],
            max_qty=100_000.0,
            step_size=meta["step_size"],
            tick_size=meta["tick_size"],
            min_notional=meta["min_notional"],
        )
