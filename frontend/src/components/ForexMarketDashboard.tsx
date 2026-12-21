"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
}

const FX_PAIRS = [
  { key: "EURUSD", label: "EUR/USD" },
  { key: "GBPUSD", label: "GBP/USD" },
  { key: "USDJPY", label: "USD/JPY" },
  { key: "USDCHF", label: "USD/CHF" },
  { key: "AUDUSD", label: "AUD/USD" },
  { key: "USDCAD", label: "USD/CAD" },
  { key: "NZDUSD", label: "NZD/USD" },
];

const TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "1d"];

function ForexCandles({ candles }: { candles: Candle[] }) {
  if (!candles || candles.length === 0) {
    return (
      <div className="h-64 flex items-center justify-center text-xs text-slate-500 border border-slate-800/80 rounded-xl bg-[#080e1a]">
        No candle data available for this currency pair.
      </div>
    );
  }
  const slice = candles.slice(-60);
  const minLow = Math.min(...slice.map((c) => c.low));
  const maxHigh = Math.max(...slice.map((c) => c.high));
  const range = Math.max(maxHigh - minLow, 0.00001);
  const w = 720;
  const h = 240;
  const pad = 16;
  const colW = (w - pad * 2) / slice.length;

  return (
    <div className="w-full overflow-hidden rounded-xl border border-slate-800/80 bg-[#080e1a] p-2">
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-56 sm:h-64">
        {slice.map((c, idx) => {
          const x = pad + idx * colW + colW / 2;
          const yHigh = pad + ((maxHigh - c.high) / range) * (h - pad * 2);
          const yLow = pad + ((maxHigh - c.low) / range) * (h - pad * 2);
          const yOpen = pad + ((maxHigh - c.open) / range) * (h - pad * 2);
          const yClose = pad + ((maxHigh - c.close) / range) * (h - pad * 2);
          const bull = c.close >= c.open;
          const color = bull ? "#38bdf8" : "#fb7185";
          const bodyTop = Math.min(yOpen, yClose);
          const bodyH = Math.max(1.5, Math.abs(yClose - yOpen));
          const bw = Math.max(2, colW * 0.6);
          return (
            <g key={`${c.time}-${idx}`}>
              <line x1={x} y1={yHigh} x2={x} y2={yLow} stroke={color} strokeWidth={1.2} />
              <rect x={x - bw / 2} y={bodyTop} width={bw} height={bodyH} fill={color} rx={1} />
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export default function ForexMarketDashboard({ summary }: { summary: any }) {
  const [selectedPair, setSelectedPair] = useState("EURUSD");
  const [timeframe, setTimeframe] = useState("5m");
  const [overview, setOverview] = useState<any>(null);
  const [chartData, setChartData] = useState<any>(null);
  const [aiSignal, setAiSignal] = useState<any>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [positions, setPositions] = useState<any[]>([]);
  const [units, setUnits] = useState(1000);
  const [paperBusy, setPaperBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [ov, ch, pos] = await Promise.all([
        apiFetch("/api/markets/forex/overview"),
        apiFetch(`/api/markets/forex/chart/${selectedPair}?interval=${timeframe}&limit=100`),
        apiFetch("/api/positions?status=OPEN&market_type=FOREX"),
      ]);
      setOverview(ov);
      setChartData(ch);
      setPositions(Array.isArray(pos) ? pos : []);
    } catch {
      // handled gracefully
    }
  }, [selectedPair, timeframe]);

  useEffect(() => {
    loadAll();
    const t = setInterval(loadAll, 20000);
    return () => clearInterval(t);
  }, [loadAll]);

  const handleAnalyze = async () => {
    setAnalyzing(true);
    setStatusMsg(null);
    try {
      const res = await apiFetch("/api/markets/forex/analyze", {
        method: "POST",
        body: JSON.stringify({ pair_key: selectedPair, timeframe }),
      });
      setAiSignal(res);
    } catch (err: any) {
      setStatusMsg(err?.message || "Forex analysis failed.");
    } finally {
      setAnalyzing(false);
    }
  };

  const handlePaperOrder = async (side: "BUY" | "SELL", entryPrice?: number, sl?: number, tp?: number) => {
    const px = entryPrice || chartData?.price;
    if (!px) {
      setStatusMsg("Live FX price unavailable for paper execution.");
      return;
    }
    setPaperBusy(true);
    setStatusMsg(null);
    try {
      await apiFetch("/api/markets/forex/paper/order", {
        method: "POST",
        body: JSON.stringify({
          pair_key: selectedPair,
          side,
          units,
          entry_price: px,
          stop_loss: sl ?? null,
          take_profit: tp ?? null,
        }),
      });
      setStatusMsg(`Forex Paper ${side} filled for ${selectedPair} (${units} units)`);
      await loadAll();
    } catch (err: any) {
      setStatusMsg(err?.message || "Forex paper order failed.");
    } finally {
      setPaperBusy(false);
    }
  };

  const handleClosePosition = async (pos: any) => {
    setPaperBusy(true);
    try {
      await apiFetch(`/api/markets/forex/paper/close/${pos.id}`, { method: "POST" });
      setStatusMsg(`Closed ${pos.symbol}`);
      await loadAll();
    } catch (err: any) {
      setStatusMsg(err?.message || "Failed to close FX position.");
    } finally {
      setPaperBusy(false);
    }
  };

  const paperAcc = summary?.market_paper_account;
  const tech = chartData?.technicals || {};

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 rounded-2xl border border-[#1d2e45] bg-[#0b1322] p-5">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold text-sky-300">
            <span className="px-2 py-0.5 rounded bg-sky-500/15 border border-sky-500/30">FOREX MARKET</span>
            <span className="text-slate-400">
              Active Session:{" "}
              <b className="text-white">
                {overview?.session?.session || overview?.session?.status || "WEEKEND / CLOSED"}
              </b>
            </span>
          </div>
          <h1 className="text-xl sm:text-2xl font-bold text-white mt-1">
            Global FX Pairs, Spreads &amp; Session Intelligence
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="rounded-xl border border-slate-800 bg-[#080f1c] px-4 py-2 text-right">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Forex Paper Balance</div>
            <div className="text-base font-bold text-sky-400">
              ${(paperAcc?.balance ?? 1000).toLocaleString("en-US", { minimumFractionDigits: 2 })}
            </div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#080f1c] px-4 py-2 text-right">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Realised P&amp;L</div>
            <div
              className={`text-base font-bold ${
                (paperAcc?.realised_pnl ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
              }`}
            >
              {(paperAcc?.realised_pnl ?? 0) >= 0 ? "+" : ""}$
              {(paperAcc?.realised_pnl ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2 })}
            </div>
          </div>
        </div>
      </div>

      {statusMsg && (
        <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-200">
          {statusMsg}
        </div>
      )}

      {/* FX Pairs Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
        {FX_PAIRS.map((p) => {
          const item = (overview?.pairs || []).find((x: any) => x.key === p.key);
          const active = selectedPair === p.key;
          const chg = item?.change_pct ?? 0;
          return (
            <button
              key={p.key}
              onClick={() => setSelectedPair(p.key)}
              className={`text-left rounded-xl border p-3 transition-all ${
                active ? "border-sky-400/60 bg-[#112036]" : "border-slate-800 bg-[#0b1322] hover:border-slate-700"
              }`}
            >
              <div className="text-[11px] font-bold text-white">{p.label}</div>
              <div className="text-sm font-mono font-semibold text-slate-100 mt-1">
                {item?.price ? item.price.toFixed(p.key.includes("JPY") ? 3 : 5) : "—"}
              </div>
              <div className="flex items-center justify-between text-[10px] mt-1">
                <span className={chg >= 0 ? "text-emerald-400" : "text-rose-400"}>
                  {chg >= 0 ? "+" : ""}
                  {chg.toFixed(2)}%
                </span>
                <span className="text-slate-500">Spd {item?.spread_pips ?? "—"}p</span>
              </div>
            </button>
          );
        })}
      </div>

      {/* Chart + AI Signal Split */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
        <div className="xl:col-span-2 rounded-2xl border border-slate-800 bg-[#0b1322] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-white">
                {chartData?.pair || selectedPair} ({timeframe})
              </h2>
              <p className="text-[11px] text-slate-400">
                Bid: <b className="text-slate-200">{chartData?.bid ?? "—"}</b> • Ask:{" "}
                <b className="text-slate-200">{chartData?.ask ?? "—"}</b> • Spread:{" "}
                <b className="text-sky-300">{chartData?.spread_pips ?? "—"} pips</b>
              </p>
            </div>
            <div className="flex flex-wrap gap-1">
              {TIMEFRAMES.map((tf) => (
                <button
                  key={tf}
                  onClick={() => setTimeframe(tf)}
                  className={`px-2.5 py-1 rounded-md text-xs font-medium ${
                    timeframe === tf ? "bg-sky-500 text-slate-950 font-semibold" : "bg-slate-900 text-slate-400 hover:text-white"
                  }`}
                >
                  {tf}
                </button>
              ))}
            </div>
          </div>

          <ForexCandles candles={chartData?.candles || []} />

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-2">
            {[
              { label: "EMA 9 / 21", val: `${tech.ema9 ?? "—"} / ${tech.ema21 ?? "—"}` },
              { label: "EMA 50", val: tech.ema50 ?? "—" },
              { label: "RSI (14)", val: tech.rsi14 ?? "—" },
              { label: "MACD Hist", val: tech.macd_hist ?? "—" },
              { label: "ATR (14)", val: tech.atr14 ?? "—" },
              { label: "Bollinger Upper", val: tech.bb_upper ?? "—" },
              { label: "Bollinger Lower", val: tech.bb_lower ?? "—" },
              { label: "Trend", val: tech.trend ?? "—" },
            ].map((t) => (
              <div key={t.label} className="rounded-lg border border-slate-800/80 bg-[#080f1c] px-3 py-2">
                <div className="text-[10px] text-slate-500">{t.label}</div>
                <div className="text-xs font-mono font-semibold text-slate-200 mt-0.5">{t.val}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Forex AI Recommendation + Quick Paper Execution */}
        <div className="rounded-2xl border border-slate-800 bg-[#0b1322] p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Forex AI Signal Engine</h2>
            <span className="text-[10px] px-2 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/30">
              FX QUANT
            </span>
          </div>

          <button
            disabled={analyzing}
            onClick={handleAnalyze}
            className="w-full py-2.5 rounded-xl bg-gradient-to-r from-sky-500 to-blue-500 text-slate-950 font-bold text-xs shadow-lg shadow-sky-500/15 disabled:opacity-60"
          >
            {analyzing ? "Analyzing Currency Pair..." : `Analyze ${selectedPair}`}
          </button>

          {aiSignal && (
            <div className="rounded-xl border border-slate-800 bg-[#080f1c] p-4 space-y-2.5 text-xs">
              <div className="flex items-center justify-between">
                <span
                  className={`px-2.5 py-1 rounded-md font-bold ${
                    aiSignal.decision === "BUY"
                      ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                      : aiSignal.decision === "SELL"
                      ? "bg-rose-500/20 text-rose-300 border border-rose-500/40"
                      : "bg-slate-800 text-slate-300"
                  }`}
                >
                  {aiSignal.decision}
                </span>
                <span className="text-slate-400">
                  Confidence: <b className="text-white">{aiSignal.confidence}%</b>
                </span>
              </div>
              <div className="grid grid-cols-3 gap-2 text-[11px]">
                <div>
                  <div className="text-slate-500">Entry</div>
                  <div className="font-mono text-white">{aiSignal.entry_price ?? "—"}</div>
                </div>
                <div>
                  <div className="text-slate-500">Stop Loss</div>
                  <div className="font-mono text-rose-400">{aiSignal.stop_loss ?? "—"}</div>
                </div>
                <div>
                  <div className="text-slate-500">Target 1</div>
                  <div className="font-mono text-emerald-400">{aiSignal.target_1 ?? "—"}</div>
                </div>
              </div>
              <p className="text-[11px] text-slate-400 leading-relaxed border-t border-slate-800 pt-2">
                {aiSignal.market_analysis}
              </p>
            </div>
          )}

          <div className="border-t border-slate-800 pt-4 space-y-2.5">
            <div className="text-xs font-semibold text-white">Paper FX Order (Units)</div>
            <input
              type="number"
              min={100}
              step={100}
              value={units}
              onChange={(e) => setUnits(Math.max(100, Number(e.target.value) || 1000))}
              className="w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-2 text-xs text-white"
            />
            <div className="grid grid-cols-2 gap-2">
              <button
                disabled={paperBusy}
                onClick={() => handlePaperOrder("BUY", aiSignal?.entry_price, aiSignal?.stop_loss, aiSignal?.target_1)}
                className="py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs"
              >
                Paper BUY
              </button>
              <button
                disabled={paperBusy}
                onClick={() => handlePaperOrder("SELL", aiSignal?.entry_price, aiSignal?.stop_loss, aiSignal?.target_1)}
                className="py-2 rounded-lg bg-rose-500 hover:bg-rose-400 text-white font-bold text-xs"
              >
                Paper SELL
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Isolated Forex Open Paper Positions */}
      <div className="rounded-2xl border border-slate-800 bg-[#0b1322] p-5 space-y-3">
        <h2 className="text-sm font-semibold text-white">Forex Open Paper Positions ({positions.length})</h2>
        {positions.length === 0 ? (
          <div className="text-xs text-slate-500">No open Forex paper positions.</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {positions.map((pos) => (
              <div key={pos.id} className="rounded-xl border border-slate-800 bg-[#080f1c] p-4 flex items-center justify-between gap-3">
                <div>
                  <div className="text-xs font-bold text-white">
                    {pos.symbol} • {pos.side}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    Units: {pos.quantity} • Entry: {pos.entry_price} • SL: {pos.stop_loss_price ?? "—"} • TP: {pos.take_profit_price ?? "—"}
                  </div>
                </div>
                <button
                  disabled={paperBusy}
                  onClick={() => handleClosePosition(pos)}
                  className="px-3 py-1.5 rounded-lg bg-rose-500/20 border border-rose-500/40 text-rose-300 text-xs font-semibold hover:bg-rose-500/30"
                >
                  Close FX
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
