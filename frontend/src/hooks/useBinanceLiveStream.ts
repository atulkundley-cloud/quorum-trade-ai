"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";

export interface LiveCandle {
  open_time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  close_time?: number;
}

export interface LiveMarketState {
  price: number;
  prevPrice: number;
  usdinrRate: number;
  priceChangePct: number;
  high24h: number;
  low24h: number;
  volume24h: number;
  candles: LiveCandle[];
  indicators: Record<string, any>;
  wsConnected: boolean;
  lastTickMs: number | null;
}

const MULTI_ASSET_SYMBOLS = new Set([
  "EURUSD",
  "GBPUSD",
  "USDJPY",
  "USDINR",
  "AUDUSD",
  "USDCAD",
  "XAUUSD",
  "XAGUSD",
  "WTIUSD",
  "NATGAS",
]);

export function useBinanceLiveStream(symbol: string, interval: string, limit = 240) {
  const [state, setState] = useState<LiveMarketState>({
    price: 0,
    prevPrice: 0,
    usdinrRate: 92.31,
    priceChangePct: 0,
    high24h: 0,
    low24h: 0,
    volume24h: 0,
    candles: [],
    indicators: {},
    wsConnected: false,
    lastTickMs: null,
  });
  const [error, setError] = useState("");
  const wsRef = useRef<WebSocket | null>(null);
  const latestPriceRef = useRef<number>(0);
  const rafRef = useRef<number | null>(null);

  useEffect(() => {
    let active = true;
    setError("");
    latestPriceRef.current = 0;

    if (MULTI_ASSET_SYMBOLS.has(symbol.toUpperCase())) {
      const pollMultiAsset = () => {
        apiFetch(`/api/binance/market/${symbol}?interval=${interval}&limit=${limit}`)
          .then((data) => {
            if (!active) return;
            setState((prev) => ({
              ...prev,
              prevPrice: prev.price || data.price,
              price: data.price,
              usdinrRate: data.usdinr_rate || prev.usdinrRate,
              priceChangePct: data.price_change_pct || 0,
              high24h: data.high_24h || data.price,
              low24h: data.low_24h || data.price,
              volume24h: data.volume_24h || 0,
              candles: data.candles || [],
              indicators: data.indicators || {},
              wsConnected: true,
              lastTickMs: Date.now(),
            }));
          })
          .catch((e: any) => {
            if (active) setError(e?.message || "Failed to load Forex/Commodity feed");
          });
      };
      pollMultiAsset();
      const timer = setInterval(pollMultiAsset, 2500);
      return () => {
        active = false;
        clearInterval(timer);
      };
    }

    // 1. Instant initial 240 candles from Binance fast public CDN (with api.binance.com fallback)
    const fetchKlines = async () => {
      const urls = [
        `https://data-api.binance.vision/api/v3/klines?symbol=${symbol.toUpperCase()}&interval=${interval}&limit=${limit}`,
        `https://api.binance.com/api/v3/klines?symbol=${symbol.toUpperCase()}&interval=${interval}&limit=${limit}`,
      ];
      for (const u of urls) {
        try {
          const r = await fetch(u);
          if (!r.ok) continue;
          const raw = await r.json();
          if (!active || !Array.isArray(raw)) return;
          const parsed: LiveCandle[] = raw.map((k: any) => ({
            open_time: Number(k[0]),
            open: parseFloat(k[1]),
            high: parseFloat(k[2]),
            low: parseFloat(k[3]),
            close: parseFloat(k[4]),
            volume: parseFloat(k[5]),
            close_time: Number(k[6]),
          }));
          const last = parsed[parsed.length - 1];
          setState((prev) => ({
            ...prev,
            candles: parsed,
            price: prev.price || (last ? last.close : 0),
            prevPrice: prev.prevPrice || (last ? last.open : 0),
          }));
          return;
        } catch {
          // try next mirror
        }
      }
    };
    fetchKlines();

    // Background indicators & 24h stats from backend
    apiFetch(`/api/binance/market/${symbol}?interval=${interval}&limit=70`)
      .then((data) => {
        if (!active) return;
        setState((prev) => ({
          ...prev,
          price: prev.price || data.price,
          prevPrice: prev.prevPrice || data.price,
          usdinrRate: data.usdinr_rate || prev.usdinrRate,
          priceChangePct: prev.priceChangePct || data.price_change_pct,
          high24h: prev.high24h || data.high_24h,
          low24h: prev.low24h || data.low_24h,
          volume24h: prev.volume24h || data.volume_24h,
          candles: prev.candles.length >= (data.candles?.length || 0) ? prev.candles : (data.candles || []),
          indicators: data.indicators || {},
        }));
      })
      .catch(() => {});

    // 2. Direct Binance WebSocket: @trade + @kline + @miniTicker (12s handshake timeout so TLS never aborts early)
    const symLower = symbol.toLowerCase();
    const streamPath = `${symLower}@trade/${symLower}@kline_${interval}/${symLower}@miniTicker`;
    const wsEndpoints = [
      `wss://stream.binance.com:9443/stream?streams=${streamPath}`,
      `wss://data-stream.binance.vision/stream?streams=${streamPath}`,
    ];
    let endpointIdx = 0;

    const schedulePriceFlush = () => {
      if (rafRef.current !== null) return;
      rafRef.current = requestAnimationFrame(() => {
        rafRef.current = null;
        if (!active) return;
        const p = latestPriceRef.current;
        if (p <= 0) return;
        setState((prev) => {
          if (prev.price === p) return prev;
          const list = prev.candles.length > 0 ? [...prev.candles] : [];
          if (list.length > 0) {
            const last = { ...list[list.length - 1] };
            last.close = p;
            if (p > last.high) last.high = p;
            if (p < last.low) last.low = p;
            list[list.length - 1] = last;
          }
          return {
            ...prev,
            prevPrice: prev.price || p,
            price: p,
            candles: list,
            lastTickMs: Date.now(),
          };
        });
      });
    };

    const connect = () => {
      if (!active) return;
      const wsUrl = wsEndpoints[endpointIdx % wsEndpoints.length];
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      const connectTimer = setTimeout(() => {
        if (ws.readyState !== WebSocket.OPEN) {
          endpointIdx += 1;
          ws.close();
        }
      }, 12000);

      ws.onopen = () => {
        clearTimeout(connectTimer);
        if (active) setState((prev) => ({ ...prev, wsConnected: true }));
      };

      ws.onmessage = (evt) => {
        if (!active) return;
        try {
          const msg = JSON.parse(evt.data);
          const d = msg.data || msg;
          if (d.e === "trade" || d.e === "aggTrade") {
            latestPriceRef.current = parseFloat(d.p);
            schedulePriceFlush();
          } else if (d.b && d.a && !d.e) {
            // @bookTicker top-of-book instant midpoint
            const bid = parseFloat(d.b);
            const ask = parseFloat(d.a);
            if (bid > 0 && ask > 0) {
              latestPriceRef.current = (bid + ask) / 2;
              schedulePriceFlush();
            }
          } else if (d.e === "24hrMiniTicker") {
            const close = parseFloat(d.c);
            const open = parseFloat(d.o);
            const pct = open > 0 ? ((close - open) / open) * 100 : 0;
            setState((prev) => ({
              ...prev,
              high24h: parseFloat(d.h),
              low24h: parseFloat(d.l),
              volume24h: parseFloat(d.v),
              priceChangePct: pct,
            }));
          } else if (d.e === "kline" && d.k) {
            const k = d.k;
            const liveCandle: LiveCandle = {
              open_time: k.t,
              open: parseFloat(k.o),
              high: parseFloat(k.h),
              low: parseFloat(k.l),
              close: parseFloat(k.c),
              volume: parseFloat(k.v),
              close_time: k.T,
            };
            latestPriceRef.current = liveCandle.close;
            setState((prev) => {
              const list = [...prev.candles];
              if (list.length === 0) {
                return { ...prev, candles: [liveCandle], price: liveCandle.close, lastTickMs: Date.now() };
              }
              const last = list[list.length - 1];
              if (last.open_time === liveCandle.open_time) {
                list[list.length - 1] = liveCandle;
              } else if (liveCandle.open_time > last.open_time) {
                list.push(liveCandle);
                if (list.length > limit) list.shift();
              }
              return {
                ...prev,
                candles: list,
                prevPrice: prev.price || liveCandle.close,
                price: liveCandle.close,
                lastTickMs: Date.now(),
              };
            });
          }
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = () => {
        clearTimeout(connectTimer);
        if (!active) return;
        setState((prev) => ({ ...prev, wsConnected: false }));
        endpointIdx += 1;
        setTimeout(connect, 1000);
      };

      ws.onerror = () => {
        ws.close();
      };
    };

    connect();

    return () => {
      active = false;
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [symbol, interval, limit]);

  return { ...state, error };
}
