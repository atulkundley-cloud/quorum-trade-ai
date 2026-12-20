import hashlib
import hmac
import math
import time
from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings


@dataclass
class SymbolFilters:
    symbol: str
    base_asset: str
    quote_asset: str
    status: str
    min_qty: float
    max_qty: float
    step_size: float
    tick_size: float
    min_notional: float

    def round_quantity(self, qty: float) -> float:
        if self.step_size <= 0:
            return qty
        d_qty = Decimal(str(qty))
        d_step = Decimal(str(self.step_size))
        rounded = (d_qty / d_step).to_integral_value(rounding=ROUND_DOWN) * d_step
        return float(rounded)

    def round_price(self, price: float) -> float:
        if self.tick_size <= 0:
            return price
        d_price = Decimal(str(price))
        d_tick = Decimal(str(self.tick_size))
        rounded = (d_price / d_tick).to_integral_value(rounding=ROUND_DOWN) * d_tick
        return float(rounded)

    def validate_order(self, qty: float, price: float) -> tuple[bool, Optional[str]]:
        if self.status != "TRADING":
            return False, f"Symbol {self.symbol} is not in TRADING status ({self.status})"
        if qty < self.min_qty:
            return False, f"Quantity {qty} below minQty {self.min_qty}"
        if self.max_qty > 0 and qty > self.max_qty:
            return False, f"Quantity {qty} above maxQty {self.max_qty}"
        notional = qty * price
        if notional < self.min_notional:
            return False, f"Order notional {notional:.4f} below minNotional {self.min_notional}"
        return True, None


class BinanceSpotClient:
    """Async Binance Spot REST API client supporting both Live and Testnet."""

    def __init__(
        self,
        api_key: str = "",
        api_secret: str = "",
        testnet: bool = True,
        timeout: float = 10.0,
    ) -> None:
        settings = get_settings()
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        self.base_url = settings.BINANCE_TESTNET_BASE_URL if testnet else settings.BINANCE_LIVE_BASE_URL
        self.public_base_url = settings.BINANCE_TESTNET_BASE_URL if testnet else "https://data-api.binance.vision"
        self.timeout = timeout

    def _sign(self, params: Dict[str, Any]) -> str:
        query_string = urlencode(params)
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"{query_string}&signature={signature}"

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-MBX-APIKEY"] = self.api_key
        return headers

    _time_offsets: Dict[str, int] = {}

    async def _sync_server_time(self) -> int:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.get(f"{self.base_url}/api/v3/time")
            if resp.status_code == 200:
                server_time = int(resp.json().get("serverTime", int(time.time() * 1000)))
                offset = server_time - int(time.time() * 1000)
                self._time_offsets[self.base_url] = offset
                return offset
        return self._time_offsets.get(self.base_url, 0)

    async def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        signed: bool = False,
    ) -> Any:
        base_params = dict(params or {})
        base = self.base_url if signed else self.public_base_url

        if signed and self.base_url not in self._time_offsets:
            await self._sync_server_time()

        for attempt in range(2):
            req_params = dict(base_params)
            url = f"{base}{path}"
            if signed:
                if not self.api_key or not self.api_secret:
                    raise ValueError("Binance API key and secret are required for signed requests.")
                offset = self._time_offsets.get(self.base_url, 0)
                req_params["timestamp"] = int(time.time() * 1000) + offset
                req_params.setdefault("recvWindow", 15000)
                query = self._sign(req_params)
                url = f"{url}?{query}"
                req_params = None

            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.request(method, url, params=req_params, headers=self._headers())
                data = resp.json() if resp.content else {}
                if resp.status_code >= 400:
                    msg = data.get("msg", resp.text) if isinstance(data, dict) else resp.text
                    code = data.get("code", resp.status_code) if isinstance(data, dict) else resp.status_code
                    if signed and code == -1021 and attempt == 0:
                        await self._sync_server_time()
                        continue
                    raise RuntimeError(f"Binance API error [{code}]: {msg}")
                return data

    # --- Public Market Data ---
    _symbols_cache: Dict[str, Any] = {"ts": 0.0, "symbols": []}

    async def get_all_spot_symbols(self, quote_asset: Optional[str] = None, search: Optional[str] = None) -> List[Dict[str, Any]]:
        """Fetch all active TRADING Spot pairs from Binance exchangeInfo with a 10-minute cache."""
        now = time.time()
        if not self._symbols_cache["symbols"] or (now - self._symbols_cache["ts"]) > 600:
            info = await self._request("GET", "/api/v3/exchangeInfo")
            parsed = []
            for s in info.get("symbols", []):
                if s.get("status") != "TRADING":
                    continue
                if s.get("isSpotTradingAllowed") is False:
                    continue
                parsed.append(
                    {
                        "symbol": s["symbol"],
                        "base_asset": s["baseAsset"],
                        "quote_asset": s["quoteAsset"],
                    }
                )
            parsed.sort(key=lambda x: x["symbol"])
            self._symbols_cache["symbols"] = parsed
            self._symbols_cache["ts"] = now

        items = self._symbols_cache["symbols"]
        if quote_asset:
            qa = quote_asset.upper()
            items = [x for x in items if x["quote_asset"] == qa]
        if search:
            q = search.upper()
            items = [x for x in items if q in x["symbol"] or q in x["base_asset"]]
        return items

    async def ping(self) -> bool:
        await self._request("GET", "/api/v3/ping")
        return True

    async def get_ticker_price(self, symbol: str) -> float:
        data = await self._request("GET", "/api/v3/ticker/price", {"symbol": symbol.upper()})
        return float(data["price"])

    async def get_all_prices(self) -> Dict[str, float]:
        data = await self._request("GET", "/api/v3/ticker/price")
        return {item["symbol"]: float(item["price"]) for item in data if "symbol" in item and "price" in item}

    async def get_24hr_ticker(self, symbol: str) -> Dict[str, Any]:
        return await self._request("GET", "/api/v3/ticker/24hr", {"symbol": symbol.upper()})

    async def get_all_24hr_tickers(self) -> List[Dict[str, Any]]:
        return await self._request("GET", "/api/v3/ticker/24hr")

    async def get_klines(self, symbol: str, interval: str = "1m", limit: int = 200) -> List[Dict[str, Any]]:
        raw = await self._request(
            "GET",
            "/api/v3/klines",
            {"symbol": symbol.upper(), "interval": interval, "limit": limit},
        )
        candles = []
        for k in raw:
            candles.append(
                {
                    "open_time": int(k[0]),
                    "open": float(k[1]),
                    "high": float(k[2]),
                    "low": float(k[3]),
                    "close": float(k[4]),
                    "volume": float(k[5]),
                    "close_time": int(k[6]),
                    "quote_volume": float(k[7]),
                    "trades": int(k[8]),
                }
            )
        return candles

    async def get_symbol_filters(self, symbol: str) -> SymbolFilters:
        info = await self._request("GET", "/api/v3/exchangeInfo", {"symbol": symbol.upper()})
        sym_info = info["symbols"][0]
        min_qty = 0.0
        max_qty = 0.0
        step_size = 0.0
        tick_size = 0.0
        min_notional = 5.0

        for f in sym_info.get("filters", []):
            ftype = f.get("filterType")
            if ftype == "LOT_SIZE":
                min_qty = float(f["minQty"])
                max_qty = float(f["maxQty"])
                step_size = float(f["stepSize"])
            elif ftype == "PRICE_FILTER":
                tick_size = float(f["tickSize"])
            elif ftype in ("MIN_NOTIONAL", "NOTIONAL"):
                min_notional = float(f.get("minNotional", 5.0))

        return SymbolFilters(
            symbol=sym_info["symbol"],
            base_asset=sym_info["baseAsset"],
            quote_asset=sym_info["quoteAsset"],
            status=sym_info["status"],
            min_qty=min_qty,
            max_qty=max_qty,
            step_size=step_size,
            tick_size=tick_size,
            min_notional=min_notional,
        )

    # --- Authenticated Spot Account & Orders ---
    async def get_account_info(self) -> Dict[str, Any]:
        return await self._request("GET", "/api/v3/account", signed=True)

    async def get_funding_balances(self) -> List[Dict[str, Any]]:
        """Fetch non-zero Funding Wallet balances (live only)."""
        if self.testnet:
            return []
        try:
            data = await self._request("POST", "/sapi/v1/asset/get-funding-asset", signed=True)
            out = []
            for b in data:
                free = float(b.get("free", 0.0))
                locked = float(b.get("locked", 0.0)) + float(b.get("freeze", 0.0))
                if free > 0 or locked > 0:
                    out.append(
                        {
                            "asset": b["asset"],
                            "free": free,
                            "locked": locked,
                            "total": free + locked,
                            "wallet_type": "FUNDING",
                        }
                    )
            return out
        except Exception:
            return []

    async def get_balances(self) -> List[Dict[str, Any]]:
        account = await self.get_account_info()
        balances = []
        for b in account.get("balances", []):
            free = float(b["free"])
            locked = float(b["locked"])
            asset = b["asset"]
            if free > 0 or locked > 0 or asset in ("USDT", "BTC", "ETH", "SOL"):
                is_earn = asset.startswith("LD") and len(asset) > 2
                balances.append(
                    {
                        "asset": asset,
                        "display_asset": asset[2:] if is_earn else asset,
                        "free": free,
                        "locked": locked,
                        "total": free + locked,
                        "wallet_type": "EARN" if is_earn else "SPOT",
                    }
                )
        funding = await self.get_funding_balances()
        balances.extend(funding)
        return balances

    async def check_api_restrictions(self) -> Dict[str, Any]:
        """Verify Spot permissions and ensure withdrawals are disabled (live API)."""
        if self.testnet:
            acc = await self.get_account_info()
            return {
                "can_trade": acc.get("canTrade", True),
                "enable_withdrawals": False,
                "enable_spot_and_margin_trading": True,
                "ip_restrict": False,
                "environment": "testnet",
            }
        data = await self._request("GET", "/sapi/v1/account/apiRestrictions", signed=True)
        return {
            "can_trade": data.get("enableSpotAndMarginTrading", False),
            "enable_withdrawals": data.get("enableWithdrawals", True),
            "enable_spot_and_margin_trading": data.get("enableSpotAndMarginTrading", False),
            "ip_restrict": data.get("ipRestrict", False),
            "environment": "live",
        }

    async def get_open_orders(self, symbol: Optional[str] = None) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {}
        if symbol:
            params["symbol"] = symbol.upper()
        return await self._request("GET", "/api/v3/openOrders", params=params, signed=True)

    async def get_order(self, symbol: str, order_id: Optional[str] = None, client_order_id: Optional[str] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"symbol": symbol.upper()}
        if order_id:
            params["orderId"] = order_id
        if client_order_id:
            params["origClientOrderId"] = client_order_id
        return await self._request("GET", "/api/v3/order", params=params, signed=True)

    async def get_my_trades(self, symbol: str, limit: int = 50) -> List[Dict[str, Any]]:
        return await self._request("GET", "/api/v3/myTrades", {"symbol": symbol.upper(), "limit": limit}, signed=True)

    async def place_spot_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity: float,
        client_order_id: str,
        price: Optional[float] = None,
        stop_price: Optional[float] = None,
        time_in_force: str = "GTC",
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "symbol": symbol.upper(),
            "side": side.upper(),
            "type": order_type.upper(),
            "quantity": f"{quantity:.8f}".rstrip("0").rstrip("."),
            "newClientOrderId": client_order_id,
            "newOrderRespType": "FULL",
        }
        if order_type.upper() in ("LIMIT", "STOP_LOSS_LIMIT", "TAKE_PROFIT_LIMIT"):
            params["timeInForce"] = time_in_force
            if price is not None:
                params["price"] = f"{price:.8f}".rstrip("0").rstrip(".")
        if stop_price is not None:
            params["stopPrice"] = f"{stop_price:.8f}".rstrip("0").rstrip(".")

        return await self._request("POST", "/api/v3/order", params=params, signed=True)

    async def cancel_order(self, symbol: str, order_id: Optional[str] = None, client_order_id: Optional[str] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"symbol": symbol.upper()}
        if order_id:
            params["orderId"] = order_id
        if client_order_id:
            params["origClientOrderId"] = client_order_id
        return await self._request("DELETE", "/api/v3/order", params=params, signed=True)
