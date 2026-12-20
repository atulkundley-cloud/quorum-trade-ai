import asyncio
import json
import time
from typing import Callable, Dict, List, Optional
import websockets

from app.core.config import get_settings


class BinanceWebSocketManager:
    """Manages Binance Spot WebSocket streams for live prices and closed-candle updates."""

    def __init__(self, symbols: List[str], timeframe: str = "1m", testnet: bool = False) -> None:
        settings = get_settings()
        self.symbols = [s.lower() for s in symbols]
        self.timeframe = timeframe
        self.base_ws_url = settings.BINANCE_WS_TESTNET_URL if testnet else settings.BINANCE_WS_LIVE_URL
        self.latest_prices: Dict[str, float] = {}
        self.last_update_ts: Dict[str, float] = {}
        self.connected: bool = False
        self._stop_event = asyncio.Event()
        self._on_closed_candle: Optional[Callable] = None

    def set_closed_candle_callback(self, cb: Callable) -> None:
        self._on_closed_candle = cb

    def is_data_fresh(self, symbol: str, max_stale_seconds: int = 90) -> bool:
        ts = self.last_update_ts.get(symbol.upper())
        if ts is None:
            return False
        return (time.time() - ts) <= max_stale_seconds

    async def start(self) -> None:
        streams = []
        for s in self.symbols:
            streams.append(f"{s}@kline_{self.timeframe}")
            streams.append(f"{s}@miniTicker")
        stream_path = "/".join(streams)
        url = f"{self.base_ws_url.rstrip('/ws')}/stream?streams={stream_path}"

        backoff = 1.0
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
                    self.connected = True
                    backoff = 1.0
                    async for raw_msg in ws:
                        if self._stop_event.is_set():
                            break
                        payload = json.loads(raw_msg)
                        data = payload.get("data", payload)
                        event_type = data.get("e")
                        if event_type == "24hrMiniTicker":
                            sym = data["s"].upper()
                            self.latest_prices[sym] = float(data["c"])
                            self.last_update_ts[sym] = time.time()
                        elif event_type == "kline":
                            k = data["k"]
                            sym = k["s"].upper()
                            self.latest_prices[sym] = float(k["c"])
                            self.last_update_ts[sym] = time.time()
                            if k.get("x") and self._on_closed_candle:
                                await self._on_closed_candle(sym, k)
            except Exception:
                self.connected = False
                if self._stop_event.is_set():
                    break
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)

    def stop(self) -> None:
        self._stop_event.set()
        self.connected = False
