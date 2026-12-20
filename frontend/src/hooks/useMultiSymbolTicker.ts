"use client";

import { useEffect, useMemo, useRef, useState } from "react";

export interface LiveTickerItem {
  price: number;
  prevPrice: number;
  change24hPct: number;
  quoteVolume: number;
  high24h: number;
  low24h: number;
  lastTickMs: number;
}

const MULTI_ASSET_SET = new Set([
  "EURUSD", "GBPUSD", "USDJPY", "USDINR", "AUDUSD", "USDCAD",
  "XAUUSD", "XAGUSD", "WTIUSD", "NATGAS",
]);

export function useMultiSymbolTicker(symbols: string[]) {
  const [ticks, setTicks] = useState<Record<string, LiveTickerItem>>({});
  const [wsConnected, setWsConnected] = useState(false);
  const [lastUpdateMs, setLastUpdateMs] = useState<number | null>(null);
  const wsRef = useRef<WebSocket | null>(null);

  const cryptoKey = useMemo(() => {
    const uniq = Array.from(
      new Set(
        symbols
          .map((s) => s.trim().toUpperCase())
          .filter((s) => s.length >= 4 && !MULTI_ASSET_SET.has(s))
      )
    ).sort();
    return uniq.join(",");
  }, [symbols]);

  useEffect(() => {
    if (!cryptoKey) {
      setWsConnected(false);
      return;
    }
    let active = true;
    const symList = cryptoKey.split(",");
    const streams = symList.map((s) => `${s.toLowerCase()}@miniTicker`).join("/");
    const endpoints = [
      `wss://stream.binance.com:9443/stream?streams=${streams}`,
      `wss://data-stream.binance.vision/stream?streams=${streams}`,
    ];
    let idx = 0;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (!active) return;
      const url = endpoints[idx % endpoints.length];
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        if (!active) {
          ws.close();
          return;
        }
        setWsConnected(true);
      };

      ws.onmessage = (ev) => {
        if (!active) return;
        try {
          const msg = JSON.parse(ev.data);
          const d = msg.data || msg;
          if (!d || !d.s || !d.c) return;
          const sym = String(d.s).toUpperCase();
          const px = parseFloat(d.c);
          const openPx = parseFloat(d.o || "0");
          const chg = openPx > 0 ? ((px - openPx) / openPx) * 100 : 0;
          const now = Date.now();
          setLastUpdateMs(now);
          setTicks((prev) => {
            const old = prev[sym];
            return {
              ...prev,
              [sym]: {
                price: px,
                prevPrice: old ? old.price : px,
                change24hPct: chg,
                quoteVolume: parseFloat(d.q || "0"),
                high24h: parseFloat(d.h || "0"),
                low24h: parseFloat(d.l || "0"),
                lastTickMs: now,
              },
            };
          });
        } catch {
          // ignore malformed frames
        }
      };

      ws.onclose = () => {
        if (!active) return;
        setWsConnected(false);
        idx += 1;
        reconnectTimer = setTimeout(connect, 1500);
      };

      ws.onerror = () => {
        ws.close();
      };
    };

    connect();

    return () => {
      active = false;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [cryptoKey]);

  return { ticks, wsConnected, lastUpdateMs };
}
