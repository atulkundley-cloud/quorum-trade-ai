"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import CleanMarketChart from "@/components/CleanMarketChart";

const FX_PAIRS = [
  { key: "EURUSD", label: "EUR/USD", decimals: 5 },
  { key: "GBPUSD", label: "GBP/USD", decimals: 5 },
  { key: "USDJPY", label: "USD/JPY", decimals: 3 },
  { key: "USDCHF", label: "USD/CHF", decimals: 5 },
  { key: "AUDUSD", label: "AUD/USD", decimals: 5 },
  { key: "USDCAD", label: "USD/CAD", decimals: 5 },
  { key: "NZDUSD", label: "NZD/USD", decimals: 5 },
];

const TIMEFRAMES = ["1m", "5m", "15m", "30m", "1h", "1d"];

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
  const [lastUpdated, setLastUpdated] = useState<string>("");

  const activePair = FX_PAIRS.find((p) => p.key === selectedPair) || FX_PAIRS[0];

  const loadAll = useCallback(async () => {
    if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
    try {
      const [ov, ch, pos] = await Promise.all([
        apiFetch("/api/markets/forex/overview"),
        apiFetch(`/api/markets/forex/chart/${selectedPair}?interval=${timeframe}&limit=240`),
        apiFetch("/api/positions?status=OPEN&market_type=FOREX"),
      ]);
      setOverview(ov);
      setChartData(ch);
      setPositions(Array.isArray(pos) ? pos : []);
      setLastUpdated(
        new Date().toLocaleTimeString("en-IN", {
          timeZone: "Asia/Kolkata",
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
          hour12: false,
        })
      );
    } catch {
      // handled gracefully
    }
  }, [selectedPair, timeframe]);

  useEffect(() => {
    loadAll();
    const t = setInterval(loadAll, 8000);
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
      setStatusMsg(`Forex Demo ${side} filled for ${selectedPair} (${units} units)`);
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
    <div className="space-y-5 text-slate-900">
      {/* Clean Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-white shadow-sm p-5">
        <div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="px-2.5 py-0.5 rounded-full bg-sky-50 border border-sky-200 text-sky-800 font-semibold">
              FOREX MARKET
            </span>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 font-medium">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              Auto-Live {lastUpdated ? `· ${lastUpdated} IST` : ""}
            </span>
            <span className="text-slate-500">
              Active Session:{" "}
              <b className="text-slate-900">
                {overview?.session?.session || overview?.session?.status || "WEEKEND / CLOSED"}
              </b>
            </span>
          </div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 mt-1.5">
            Global FX Pairs, Spreads &amp; Session Intelligence
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-2 text-right">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Forex Demo Balance</div>
            <div className="text-base font-bold text-sky-700 tabular-nums">
              ${(paperAcc?.balance ?? 1000).toLocaleString("en-US", { minimumFractionDigits: 2 })}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-2 text-right">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Realised P&amp;L</div>
            <div
              className={`text-base font-bold tabular-nums ${
                (paperAcc?.realised_pnl ?? 0) >= 0 ? "text-emerald-600" : "text-rose-600"
              }`}
            >
              {(paperAcc?.realised_pnl ?? 0) >= 0 ? "+" : ""}$
              {(paperAcc?.realised_pnl ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2 })}
            </div>
          </div>
        </div>
      </div>

      {statusMsg && (
        <div className="rounded-xl border border-sky-200 bg-sky-50 px-4 py-2.5 text-xs text-sky-900 font-medium">
          {statusMsg}
        </div>
      )}

      {/* FX Pairs Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2.5">
        {FX_PAIRS.map((p) => {
          const item = (overview?.pairs || []).find((x: any) => x.key === p.key || x.pair_key === p.key);
          const active = selectedPair === p.key;
          const chg = Number(item?.change_pct ?? 0);
          return (
            <button
              key={p.key}
              type="button"
              onClick={() => setSelectedPair(p.key)}
              className={`text-left rounded-xl border p-3 transition-all shadow-sm ${
                active
                  ? "border-sky-500 bg-sky-50/70 ring-1 ring-sky-500/20"
                  : "border-slate-200 bg-white hover:border-slate-300"
              }`}
            >
              <div className="text-[11px] font-bold text-slate-900">{p.label}</div>
              <div className="text-sm font-mono font-bold text-slate-900 mt-1 tabular-nums">
                {item?.price ? Number(item.price).toFixed(p.decimals) : "—"}
              </div>
              <div className="flex items-center justify-between text-[10px] mt-1">
                <span className={`font-semibold ${chg >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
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
        <div className="xl:col-span-2 rounded-2xl border border-slate-200 bg-white shadow-sm p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-bold text-slate-900">
                {chartData?.pair || activePair.label} Live Chart ({timeframe})
              </h2>
              <p className="text-[11px] text-slate-500">
                Bid: <b className="text-slate-900">{chartData?.bid ?? "—"}</b> • Ask:{" "}
                <b className="text-slate-900">{chartData?.ask ?? "—"}</b> • Spread:{" "}
                <b className="text-sky-700">{chartData?.spread_pips ?? "—"} pips</b>
              </p>
            </div>
            <div className="flex flex-nowrap overflow-x-auto gap-1 pb-0.5 max-w-full">
              {TIMEFRAMES.map((tf) => (
                <button
                  key={tf}
                  type="button"
                  onClick={() => setTimeframe(tf)}
                  className={`shrink-0 px-2.5 py-1 rounded-lg text-xs font-semibold border ${
                    timeframe === tf
                      ? "bg-sky-600 text-white border-sky-600"
                      : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {tf}
                </button>
              ))}
            </div>
          </div>

          <CleanMarketChart
            candles={chartData?.candles || []}
            symbol={activePair.label}
            decimals={activePair.decimals}
          />

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-1">
            {[
              { label: "EMA 9 / 21", val: `${tech.ema_9 ?? tech.ema9 ?? "—"} / ${tech.ema_21 ?? tech.ema21 ?? "—"}` },
              { label: "EMA 50", val: tech.ema_50 ?? tech.ema50 ?? "—" },
              { label: "RSI (14)", val: tech.rsi_14 ?? tech.rsi14 ?? "—" },
              { label: "MACD Hist", val: tech.macd_hist ?? "—" },
              { label: "ATR (14)", val: tech.atr_14 ?? tech.atr14 ?? "—" },
              { label: "Bollinger Upper", val: tech.bb_upper ?? "—" },
              { label: "Bollinger Lower", val: tech.bb_lower ?? "—" },
              { label: "Trend", val: tech.trend ?? "—" },
            ].map((t) => (
              <div key={t.label} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
                <div className="text-[10px] font-medium text-slate-500">{t.label}</div>
                <div className="text-xs font-mono font-bold text-slate-900 mt-0.5">{t.val}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Forex AI Recommendation + Quick Paper Execution */}
        <div className="rounded-2xl border border-slate-200 bg-white shadow-sm p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900">Forex AI Signal Engine</h2>
            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-sky-50 text-sky-700 border border-sky-200">
              FX QUANT
            </span>
          </div>

          <button
            type="button"
            disabled={analyzing}
            onClick={handleAnalyze}
            className="w-full py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-bold text-xs disabled:opacity-60"
          >
            {analyzing ? "Analyzing Currency Pair..." : `Analyze ${activePair.label}`}
          </button>

          {aiSignal && (
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 space-y-2.5 text-xs">
              <div className="flex items-center justify-between">
                <span
                  className={`px-2.5 py-1 rounded-lg font-bold ${
                    aiSignal.decision === "BUY"
                      ? "bg-emerald-600 text-white"
                      : aiSignal.decision === "SELL"
                      ? "bg-rose-600 text-white"
                      : "bg-slate-200 text-slate-800"
                  }`}
                >
                  {aiSignal.decision}
                </span>
                <span className="text-slate-600">
                  Confidence: <b className="text-slate-900">{aiSignal.confidence}%</b>
                </span>
              </div>
              <div className="grid grid-cols-3 gap-2 text-[11px]">
                <div>
                  <div className="text-slate-500">Entry</div>
                  <div className="font-mono font-bold text-slate-900">{aiSignal.entry_price ?? "—"}</div>
                </div>
                <div>
                  <div className="text-slate-500">Stop Loss</div>
                  <div className="font-mono font-bold text-rose-600">{aiSignal.stop_loss ?? "—"}</div>
                </div>
                <div>
                  <div className="text-slate-500">Target 1</div>
                  <div className="font-mono font-bold text-emerald-600">{aiSignal.target_1 ?? "—"}</div>
                </div>
              </div>
              <p className="text-[11px] text-slate-600 leading-relaxed border-t border-slate-200 pt-2">
                {aiSignal.market_analysis}
              </p>
            </div>
          )}

          <div className="border-t border-slate-200 pt-4 space-y-2.5">
            <div className="text-xs font-bold text-slate-900">Demo FX Order (Units)</div>
            <input
              type="number"
              min={100}
              step={100}
              value={units}
              onChange={(e) => setUnits(Math.max(100, Number(e.target.value) || 1000))}
              className="w-full rounded-lg bg-white border border-slate-300 px-3 py-2 text-xs font-semibold text-slate-900"
            />
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                disabled={paperBusy}
                onClick={() => handlePaperOrder("BUY", aiSignal?.entry_price, aiSignal?.stop_loss, aiSignal?.target_1)}
                className="py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-xs"
              >
                Demo BUY
              </button>
              <button
                type="button"
                disabled={paperBusy}
                onClick={() => handlePaperOrder("SELL", aiSignal?.entry_price, aiSignal?.stop_loss, aiSignal?.target_1)}
                className="py-2 rounded-lg bg-rose-600 hover:bg-rose-500 text-white font-bold text-xs"
              >
                Demo SELL
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Isolated Forex Open Paper Positions */}
      <div className="rounded-2xl border border-slate-200 bg-white shadow-sm p-5 space-y-3">
        <h2 className="text-sm font-bold text-slate-900">Forex Open Demo Positions ({positions.length})</h2>
        {positions.length === 0 ? (
          <div className="text-xs text-slate-500">No open Forex demo positions.</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {positions.map((pos) => (
              <div key={pos.id} className="rounded-xl border border-slate-200 bg-slate-50 p-4 flex items-center justify-between gap-3">
                <div>
                  <div className="text-xs font-bold text-slate-900">
                    {pos.symbol} • {pos.side}
                  </div>
                  <div className="text-[11px] text-slate-600 mt-0.5">
                    Units: {pos.quantity} • Entry: {pos.entry_price} • SL: {pos.stop_loss_price ?? "—"} • TP: {pos.take_profit_price ?? "—"}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={paperBusy}
                  onClick={() => handleClosePosition(pos)}
                  className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-semibold"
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
