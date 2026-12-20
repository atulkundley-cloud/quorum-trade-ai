"use client";

import React, { useEffect, useMemo, useState } from "react";
import { Cpu, RefreshCw, Search } from "lucide-react";
import { apiFetch, formatINR, formatNum } from "@/lib/api";
import { useMultiSymbolTicker } from "@/hooks/useMultiSymbolTicker";

type TabId = "gainers" | "losers" | "fluctuation" | "volume" | "scalping";

export default function TopMarketMovers({
  onQuickAnalyze,
}: {
  onQuickAnalyze: (symbol: string, timeframe: "1m" | "3m" | "5m" | "15m") => void;
}) {
  const [tab, setTab] = useState<TabId>("gainers");
  const [quote, setQuote] = useState("USDT");
  const [search, setSearch] = useState("");
  const [timeframe, setTimeframe] = useState<"1m" | "3m" | "5m" | "15m">("1m");
  const [sortBy, setSortBy] = useState("pct_change");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  const loadMovers = () => {
    setLoading(true);
    apiFetch(
      `/api/binance/movers?quote=${encodeURIComponent(quote)}&q=${encodeURIComponent(search)}&sort_by=${encodeURIComponent(sortBy)}&timeframe=${encodeURIComponent(timeframe)}`
    )
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    const t = setTimeout(loadMovers, 200);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [quote, search, sortBy, timeframe]);

  useEffect(() => {
    const iv = setInterval(loadMovers, 20000);
    return () => clearInterval(iv);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [quote, search, sortBy, timeframe]);

  const rows: any[] = useMemo(() => {
    if (!data) return [];
    if (tab === "gainers") return data.top_gainers || [];
    if (tab === "losers") return data.top_losers || [];
    if (tab === "fluctuation") return data.high_fluctuation || [];
    if (tab === "volume") return data.high_volume || [];
    return data.scalping_opportunities || [];
  }, [data, tab]);

  const symbols = useMemo(() => rows.map((r) => r.symbol), [rows]);
  const { ticks, wsConnected, lastUpdateMs } = useMultiSymbolTicker(symbols);
  const rate = data?.usdinr_rate || 92.31;

  const tabs: { id: TabId; label: string }[] = [
    { id: "gainers", label: "Top Gainers" },
    { id: "losers", label: "Top Losers" },
    { id: "fluctuation", label: "High Fluctuation" },
    { id: "volume", label: "High Volume" },
    { id: "scalping", label: "Scalping Opportunities" },
  ];

  return (
    <div className="nt-card p-4 sm:p-5 space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <h3 className="text-xs font-semibold text-[#edf5ff]">Top Market Movers &amp; Opportunities</h3>
          <span
            className={`text-[10px] px-2 py-0.5 rounded-full border inline-flex items-center gap-1.5 ${
              wsConnected
                ? "border-[#267c63] bg-[#123b34]/60 text-[#54f0bd]"
                : "border-[#29415b] bg-[#101e30] text-[#8294ad]"
            }`}
          >
            <span className={`w-1.5 h-1.5 rounded-full ${wsConnected ? "bg-[#54f0bd] animate-pulse" : "bg-[#8294ad]"}`} />
            {wsConnected
              ? `LIVE WS${lastUpdateMs ? ` · ${new Date(lastUpdateMs).toLocaleTimeString([], { hour12: false })}` : ""}`
              : "LIVE FEED"}
          </span>
        </div>

        {/* Filters & Sorting Controls */}
        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <div className="flex items-center gap-1.5 bg-[#090d14] border border-[#29415b] rounded-lg px-2 py-1">
            <Search className="w-3 h-3 text-[#8294ad]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search coin..."
              className="w-24 sm:w-28 bg-transparent text-[11px] text-[#edf5ff] focus:outline-none"
            />
          </div>
          <select
            value={quote}
            onChange={(e) => setQuote(e.target.value)}
            className="bg-[#090d14] border border-[#29415b] rounded-lg px-2 py-1 text-[11px] text-[#cfe0f4]"
          >
            <option value="USDT">USDT</option>
            <option value="FDUSD">FDUSD</option>
            <option value="BTC">BTC</option>
            <option value="ALL">ALL</option>
          </select>
          <select
            value={timeframe}
            onChange={(e) => setTimeframe(e.target.value as any)}
            className="bg-[#090d14] border border-[#29415b] rounded-lg px-2 py-1 text-[11px] text-[#cfe0f4]"
          >
            <option value="1m">1M</option>
            <option value="3m">3M</option>
            <option value="5m">5M</option>
            <option value="15m">15M</option>
          </select>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="bg-[#090d14] border border-[#29415b] rounded-lg px-2 py-1 text-[11px] text-[#cfe0f4]"
          >
            <option value="pct_change">Sort: % Change</option>
            <option value="price_change">Sort: Price Change</option>
            <option value="volatility">Sort: Volatility</option>
            <option value="volume">Sort: Volume</option>
            <option value="liquidity">Sort: Liquidity</option>
            <option value="1m_change">Sort: 1m Move</option>
            <option value="5m_change">Sort: 5m Move</option>
          </select>
          <button
            type="button"
            onClick={loadMovers}
            className="p-1.5 rounded-lg border border-[#29415b] bg-[#101e30] text-[#cfe0f4] hover:border-[#54f0bd]"
            title="Refresh rankings"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* 5 Dashboard Tabs */}
      <div className="flex flex-wrap gap-1.5">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`px-3 py-1.5 rounded-lg text-[11px] font-semibold border transition-all ${
              tab === t.id
                ? "border-[#54f0bd]/60 bg-[#123b34]/70 text-[#54f0bd]"
                : "border-[#29415b] bg-[#090d14] text-[#8294ad] hover:text-white"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Mobile Vertically Stacked Cards (Zero Horizontal Overflow) */}
      <div className="md:hidden space-y-2.5">
        {rows.length === 0 && (
          <div className="py-5 text-center text-xs text-[#7f93ad]">
            {loading ? "Loading live market rankings..." : "No matching instruments found."}
          </div>
        )}
        {rows.map((r) => {
          const tick = ticks[r.symbol];
          const livePx = tick ? tick.price : r.price;
          const prevPx = tick ? tick.prevPrice : livePx;
          const pct24 = tick && tick.change24hPct ? tick.change24hPct : r.change_24h_pct;
          return (
            <div key={r.symbol} className="rounded-xl border border-[#25364d] bg-[#090d14] p-3 space-y-2 tabular-nums">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-bold text-sm text-[#edf5ff] truncate">{r.symbol}</div>
                  <div className="text-[10px] text-[#8294ad]">
                    {tab === "scalping" ? `${r.setup_bias} · Score ${r.score}` : `Vol $${formatNum((tick?.quoteVolume || r.quote_volume || 0) / 1_000_000, 2)}M · Range ${formatNum(r.range_pct || 0, 2)}%`}
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <div
                    className={`text-sm font-bold ${
                      livePx > prevPx ? "text-[#54f0bd]" : livePx < prevPx ? "text-[#ff718e]" : "text-[#edf5ff]"
                    }`}
                  >
                    {formatINR(livePx * rate)}
                  </div>
                  <div className={`text-[10px] font-semibold ${pct24 >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}`}>
                    ${livePx < 10 ? formatNum(livePx, 4) : formatNum(livePx, 2)} · {pct24 >= 0 ? "+" : ""}{formatNum(pct24, 2)}%
                  </div>
                </div>
              </div>
              {tab !== "scalping" ? (
                <div className="flex items-center justify-between text-[10px] text-[#8294ad]">
                  <span>1m: <strong className={r.change_1m_pct >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}>{formatNum(r.change_1m_pct, 2)}%</strong></span>
                  <span>5m: <strong className={r.change_5m_pct >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}>{formatNum(r.change_5m_pct, 2)}%</strong></span>
                  <span>15m: <strong className={r.change_15m_pct >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}>{formatNum(r.change_15m_pct, 2)}%</strong></span>
                </div>
              ) : (
                <div className="text-[10px] text-[#8294ad] flex flex-wrap gap-x-3">
                  <span>SL: <strong className="text-[#ff718e]">${formatNum(r.potential_sl, 4)}</strong></span>
                  <span>TP: <strong className="text-[#54f0bd]">${formatNum(r.potential_tp, 4)}</strong></span>
                  <span>R:R <strong className="text-[#edf5ff]">{formatNum(r.rr_ratio, 1)}R</strong></span>
                </div>
              )}
              <button
                type="button"
                onClick={() => onQuickAnalyze(r.symbol, timeframe)}
                className="w-full inline-flex items-center justify-center gap-1.5 py-2 rounded-lg bg-[#14243a] border border-[#2a405c] hover:border-[#54f0bd] text-xs font-semibold text-[#54f0bd]"
              >
                <Cpu className="w-3.5 h-3.5" />
                QUICK ANALYZE
              </button>
            </div>
          );
        })}
      </div>

      {/* Desktop Table */}
      <div className="hidden md:block overflow-x-auto">
        {tab !== "scalping" ? (
          <table className="w-full text-xs text-left tabular-nums">
            <thead className="text-[10px] uppercase tracking-wider text-[#8294ad] border-b border-[#25364d]">
              <tr>
                <th className="py-2 pr-3">Instrument</th>
                <th className="py-2 pr-3">Price (₹ / $)</th>
                <th className="py-2 pr-3">24h %</th>
                <th className="py-2 pr-3">1m / 5m / 15m</th>
                <th className="py-2 pr-3">Quote Volume</th>
                <th className="py-2 pr-3">Volatility (Range)</th>
                <th className="py-2">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1a293d]">
              {rows.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-[#7f93ad]">
                    {loading ? "Loading live market rankings..." : "No matching instruments found."}
                  </td>
                </tr>
              )}
              {rows.map((r) => {
                const tick = ticks[r.symbol];
                const livePx = tick ? tick.price : r.price;
                const prevPx = tick ? tick.prevPrice : livePx;
                const pct24 = tick && tick.change24hPct ? tick.change24hPct : r.change_24h_pct;
                return (
                  <tr key={r.symbol} className="hover:bg-[#101e30]/60 transition-colors">
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-[#edf5ff]">{r.symbol}</div>
                      <div className="text-[10px] text-[#8294ad]">{r.base_asset}/{r.quote_asset}</div>
                    </td>
                    <td className="py-2.5 pr-3">
                      <div
                        className={`font-semibold ${
                          livePx > prevPx ? "text-[#54f0bd]" : livePx < prevPx ? "text-[#ff718e]" : "text-[#edf5ff]"
                        }`}
                      >
                        {formatINR(livePx * rate)}
                      </div>
                      <div className="text-[10px] text-[#8294ad]">${livePx < 10 ? formatNum(livePx, 4) : formatNum(livePx, 2)}</div>
                    </td>
                    <td className={`py-2.5 pr-3 font-bold ${pct24 >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}`}>
                      {pct24 >= 0 ? "+" : ""}{formatNum(pct24, 2)}%
                    </td>
                    <td className="py-2.5 pr-3 text-[11px]">
                      <span className={r.change_1m_pct >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}>
                        {formatNum(r.change_1m_pct, 2)}%
                      </span>{" "}
                      /{" "}
                      <span className={r.change_5m_pct >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}>
                        {formatNum(r.change_5m_pct, 2)}%
                      </span>{" "}
                      /{" "}
                      <span className={r.change_15m_pct >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}>
                        {formatNum(r.change_15m_pct, 2)}%
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 text-[#cfe0f4]">
                      ${formatNum((tick?.quoteVolume || r.quote_volume) / 1_000_000, 2)}M
                      <div className="text-[10px] text-[#8294ad]">Vol {formatNum(r.volume_ratio, 2)}x</div>
                    </td>
                    <td className="py-2.5 pr-3 text-[#cfe0f4]">
                      {formatNum(r.range_pct, 2)}%
                      <div className="text-[10px] text-[#8294ad]">ATR {formatNum(r.atr_pct, 2)}%</div>
                    </td>
                    <td className="py-2.5">
                      <button
                        type="button"
                        onClick={() => onQuickAnalyze(r.symbol, timeframe)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#14243a] border border-[#2a405c] hover:border-[#54f0bd] text-[11px] font-semibold text-[#54f0bd]"
                      >
                        <Cpu className="w-3 h-3" />
                        QUICK ANALYZE
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <table className="w-full text-xs text-left tabular-nums">
            <thead className="text-[10px] uppercase tracking-wider text-[#8294ad] border-b border-[#25364d]">
              <tr>
                <th className="py-2 pr-3">Symbol</th>
                <th className="py-2 pr-3">Price</th>
                <th className="py-2 pr-3">Trend / Vol</th>
                <th className="py-2 pr-3">AI Consensus</th>
                <th className="py-2 pr-3">Entry / SL / TP</th>
                <th className="py-2 pr-3">R:R</th>
                <th className="py-2">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1a293d]">
              {rows.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-[#7f93ad]">
                    No valid scalping setups right now (never fabricating signals).
                  </td>
                </tr>
              )}
              {rows.map((r) => {
                const tick = ticks[r.symbol];
                const livePx = tick ? tick.price : r.price;
                const ai = r.ai_consensus;
                return (
                  <tr key={r.symbol} className="hover:bg-[#101e30]/60 transition-colors">
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-[#edf5ff]">{r.symbol}</div>
                      <div className="text-[10px] text-[#8294ad]">Score {r.score}/105</div>
                    </td>
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-[#edf5ff]">{formatINR(livePx * rate)}</div>
                      <div className="text-[10px] text-[#8294ad]">${formatNum(livePx, 4)}</div>
                    </td>
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-[#cfe0f4]">{r.setup_bias}</div>
                      <div className="text-[10px] text-[#8294ad]">
                        Vol {formatNum(r.volume_ratio, 2)}x · ATR {formatNum(r.atr_pct, 2)}%
                      </div>
                    </td>
                    <td className="py-2.5 pr-3 text-[11px]">
                      {ai ? (
                        <span className={ai.unanimous && ai.approved_for_risk ? "text-[#54f0bd] font-semibold" : "text-[#f8c66b]"}>
                          {ai.final_decision} ({ai.unanimous ? "APPROVED" : "PENDING/MIXED"})
                        </span>
                      ) : (
                        <span className="text-[#8294ad]">Not analyzed yet — click Quick Analyze</span>
                      )}
                    </td>
                    <td className="py-2.5 pr-3 text-[11px]">
                      ${formatNum(r.potential_entry, 4)} / <span className="text-[#ff718e]">${formatNum(r.potential_sl, 4)}</span> /{" "}
                      <span className="text-[#54f0bd]">${formatNum(r.potential_tp, 4)}</span>
                    </td>
                    <td className="py-2.5 pr-3 text-[#edf5ff] font-semibold">{formatNum(r.rr_ratio, 1)}R</td>
                    <td className="py-2.5">
                      <button
                        type="button"
                        onClick={() => onQuickAnalyze(r.symbol, timeframe)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#14243a] border border-[#2a405c] hover:border-[#54f0bd] text-[11px] font-semibold text-[#54f0bd]"
                      >
                        <Cpu className="w-3 h-3" />
                        QUICK ANALYZE
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
