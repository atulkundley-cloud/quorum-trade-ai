"use client";

import React, { useEffect, useState } from "react";
import { Sparkles } from "lucide-react";
import AppShell from "@/components/AppShell";
import PriceChart from "@/components/PriceChart";
import QuickAIRecommendModal from "@/components/QuickAIRecommendModal";
import SymbolPicker from "@/components/SymbolPicker";
import { useBinanceLiveStream } from "@/hooks/useBinanceLiveStream";
import { apiFetch, formatINR, formatNum } from "@/lib/api";

export default function LiveMarketPage() {
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [interval, setIntervalVal] = useState("1m");
  const [quickOpen, setQuickOpen] = useState(false);
  const live = useBinanceLiveStream(symbol, interval, 240);
  const [summary, setSummary] = useState<any>(null);
  const [side, setSide] = useState<"BUY" | "SELL">("BUY");
  const [amountInr, setAmountInr] = useState("1000");
  const [stopLoss, setStopLoss] = useState("");
  const [takeProfit, setTakeProfit] = useState("");
  const [confirmLive, setConfirmLive] = useState(false);
  const [orderBusy, setOrderBusy] = useState(false);
  const [orderMsg, setOrderMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [scanner, setScanner] = useState<any[]>([]);
  const [scanning, setScanning] = useState(false);
  const [evalMsg, setEvalMsg] = useState("");

  const loadSummary = () => {
    apiFetch("/api/dashboard/summary").then(setSummary).catch(() => {});
  };

  const loadScanner = async () => {
    setScanning(true);
    try {
      const res = await apiFetch("/api/binance/scanner?limit=8");
      setScanner(res.candidates || []);
    } catch {
      // ignore
    } finally {
      setScanning(false);
    }
  };

  const evaluateBest = async () => {
    setEvalMsg("Scanning all Binance USDT pairs and running enabled AI(s)...");
    try {
      const res = await apiFetch("/api/binance/scanner/evaluate-best", { method: "POST" });
      if (res.best_candidate) {
        setSymbol(res.best_candidate.symbol);
        setEvalMsg(
          `Best Setup: ${res.best_candidate.symbol} (Score ${res.best_candidate.score}) → ${res.evaluation?.status}: ${res.evaluation?.reason || "Executed"}`
        );
      } else {
        setEvalMsg(res.reason || "No setup found.");
      }
    } catch (err: any) {
      setEvalMsg(`Error: ${err.message}`);
    }
  };

  useEffect(() => {
    loadScanner();
    loadSummary();
  }, []);

  const submitManualOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    setOrderBusy(true);
    setOrderMsg(null);
    try {
      const payload: any = {
        symbol,
        side,
        confirm_live: confirmLive,
      };
      if (parseFloat(amountInr) > 0) {
        payload.amount_inr = parseFloat(amountInr);
      }
      if (stopLoss.trim()) payload.stop_loss = parseFloat(stopLoss);
      if (takeProfit.trim()) payload.take_profit = parseFloat(takeProfit);
      const res = await apiFetch("/api/manual/order", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (side === "BUY") {
        setOrderMsg({
          ok: true,
          text: `${res.mode} BUY filled: ${res.quantity ?? res.executed_qty} ${res.symbol} @ $${formatNum(res.entry_price ?? res.avg_price, 4)}`,
        });
      } else {
        setOrderMsg({
          ok: true,
          text: `${res.mode} SELL closed: ${res.quantity} ${res.symbol} @ $${formatNum(res.exit_price ?? res.avg_price, 4)}${
            res.net_pnl_inr != null ? ` (Net P&L: ${formatINR(res.net_pnl_inr)})` : ""
          }`,
        });
      }
      loadSummary();
    } catch (err: any) {
      setOrderMsg({ ok: false, text: err.message || "Manual order failed." });
    } finally {
      setOrderBusy(false);
    }
  };

  const isLiveWallet = summary?.selected_wallet === "BINANCE" && summary?.trading_mode === "LIVE";
  const estQty =
    live.price > 0 && parseFloat(amountInr) > 0
      ? parseFloat(amountInr) / (live.usdinrRate || 92.31) / live.price
      : 0;

  const ind = live.indicators || {};

  return (
    <AppShell title="Live Market & Indicators">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 bg-[#0d131d] border border-slate-800 rounded-lg p-3">
          <div className="flex flex-wrap items-center gap-3">
            <SymbolPicker value={symbol} onChange={setSymbol} />
            {live.price > 0 && (
              <div className="flex flex-wrap items-center gap-3 text-xs tabular-nums">
                <span
                  className={`text-base font-semibold ${
                    live.price > live.prevPrice
                      ? "text-emerald-400"
                      : live.price < live.prevPrice
                      ? "text-rose-400"
                      : "text-slate-100"
                  }`}
                >
                  {formatINR(symbol.toUpperCase() === "USDINR" ? live.price : live.price * live.usdinrRate)}
                </span>
                {symbol.toUpperCase() !== "USDINR" && (
                  <span className="text-xs font-medium text-slate-400">
                    ${live.price < 10 ? formatNum(live.price, 4) : formatNum(live.price, 2)}
                  </span>
                )}
                <span className={live.priceChangePct >= 0 ? "text-emerald-400" : "text-rose-400"}>
                  24h: {formatNum(live.priceChangePct, 2)}%
                </span>
                <span className="text-slate-400">H: ${formatNum(live.high24h, 2)}</span>
                <span className="text-slate-400">L: ${formatNum(live.low24h, 2)}</span>
                <span className="text-slate-400">Vol: {formatNum(live.volume24h, 2)}</span>
                <span
                  className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                    live.wsConnected ? "bg-emerald-950 text-emerald-300" : "bg-slate-800 text-slate-400"
                  }`}
                >
                  {live.wsConnected
                    ? `● LIVE BINANCE WS${live.lastTickMs ? ` · ${new Date(live.lastTickMs).toLocaleTimeString([], { hour12: false })}.${String(live.lastTickMs % 1000).padStart(3, "0")}` : ""}`
                    : "CONNECTING WS..."}
                </span>
              </div>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {["1m", "3m", "5m", "15m"].map((tf) => (
              <button
                key={tf}
                onClick={() => setIntervalVal(tf)}
                className={`px-2.5 py-1 rounded text-xs font-medium ${
                  interval === tf ? "bg-emerald-700 text-white" : "bg-[#090d14] text-slate-400 border border-slate-800"
                }`}
              >
                {tf}
              </button>
            ))}
            <button
              type="button"
              onClick={() => setQuickOpen(true)}
              className="ml-2 inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-gradient-to-r from-[#1e9d87] to-[#287fc5] text-xs font-bold text-white"
            >
              <Sparkles className="w-3.5 h-3.5" />
              QUICK AI RECOMMENDATION
            </button>
          </div>
        </div>

        <QuickAIRecommendModal
          open={quickOpen}
          initialSymbol={symbol}
          initialTimeframe={(["1m", "3m", "5m", "15m"].includes(interval) ? interval : "1m") as any}
          onClose={() => setQuickOpen(false)}
          onTradeExecuted={loadSummary}
        />

        {live.error && <div className="p-3 rounded bg-rose-950/60 border border-rose-800 text-xs text-rose-300">{live.error}</div>}

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="lg:col-span-2">
            <PriceChart candles={live.candles} livePrice={live.price} height={340} />
          </div>

          {/* Manual Trade Execution Ticket */}
          <form onSubmit={submitManualOrder} className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-3 flex flex-col justify-between">
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">Manual Trade</h2>
                <span
                  className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                    isLiveWallet
                      ? "bg-emerald-950 text-emerald-300 border border-emerald-700"
                      : "bg-amber-950 text-amber-300 border border-amber-700"
                  }`}
                >
                  {isLiveWallet ? "REAL BINANCE" : "DEMO WALLET"}
                </span>
              </div>

              <div className="text-[11px] text-slate-400 flex justify-between">
                <span>Available Capital:</span>
                <span className="text-slate-100 font-semibold">{formatINR(summary?.available_capital_inr ?? 0)}</span>
              </div>

              <div className="grid grid-cols-2 gap-1.5">
                <button
                  type="button"
                  onClick={() => setSide("BUY")}
                  className={`py-2 rounded text-xs font-bold transition-colors ${
                    side === "BUY" ? "bg-emerald-600 text-white" : "bg-[#090d14] text-slate-400 border border-slate-800"
                  }`}
                >
                  BUY
                </button>
                <button
                  type="button"
                  onClick={() => setSide("SELL")}
                  className={`py-2 rounded text-xs font-bold transition-colors ${
                    side === "SELL" ? "bg-rose-600 text-white" : "bg-[#090d14] text-slate-400 border border-slate-800"
                  }`}
                >
                  SELL
                </button>
              </div>

              <div className="space-y-1.5">
                <label className="text-[11px] text-slate-400 block">
                  {side === "BUY" ? "Buy Amount (₹ INR)" : "Sell Amount (₹ INR — leave 0 to sell all)"}
                </label>
                <input
                  type="number"
                  min="0"
                  step="any"
                  value={amountInr}
                  onChange={(e) => setAmountInr(e.target.value)}
                  className="w-full px-3 py-1.5 rounded bg-[#090d14] border border-slate-700 text-xs text-slate-100"
                />
                <div className="flex flex-wrap gap-1 text-[10px]">
                  {["500", "1000", "2500", "5000"].map((amt) => (
                    <button
                      key={amt}
                      type="button"
                      onClick={() => setAmountInr(amt)}
                      className="px-2 py-0.5 rounded bg-[#090d14] border border-slate-800 text-slate-300 hover:border-emerald-500"
                    >
                      ₹{amt}
                    </button>
                  ))}
                  {side === "SELL" && (
                    <button
                      type="button"
                      onClick={() => setAmountInr("0")}
                      className="px-2 py-0.5 rounded bg-rose-950/50 border border-rose-800 text-rose-300 hover:border-rose-500"
                    >
                      100% (All)
                    </button>
                  )}
                </div>
                <div className="text-[10px] text-slate-400">
                  Est. Qty: <span className="text-slate-200 font-semibold">{formatNum(estQty, 6)} {symbol}</span>
                </div>
              </div>

              {side === "BUY" && (
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="text-[10px] text-slate-400 block mb-1">Stop-Loss ($ opt)</label>
                    <input
                      type="number"
                      step="any"
                      placeholder="Auto (-1%)"
                      value={stopLoss}
                      onChange={(e) => setStopLoss(e.target.value)}
                      className="w-full px-2.5 py-1.5 rounded bg-[#090d14] border border-slate-700 text-xs text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="text-[10px] text-slate-400 block mb-1">Take-Profit ($ opt)</label>
                    <input
                      type="number"
                      step="any"
                      placeholder="Auto (+2%)"
                      value={takeProfit}
                      onChange={(e) => setTakeProfit(e.target.value)}
                      className="w-full px-2.5 py-1.5 rounded bg-[#090d14] border border-slate-700 text-xs text-slate-100"
                    />
                  </div>
                </div>
              )}

              {isLiveWallet && (
                <label className="flex items-center gap-2 text-[11px] text-amber-300 bg-amber-950/30 border border-amber-800/50 rounded p-2">
                  <input
                    type="checkbox"
                    checked={confirmLive}
                    onChange={(e) => setConfirmLive(e.target.checked)}
                  />
                  Confirm real Binance Spot order
                </label>
              )}

              {orderMsg && (
                <div
                  className={`p-2 rounded text-[11px] border ${
                    orderMsg.ok
                      ? "bg-emerald-950/40 border-emerald-700 text-emerald-300"
                      : "bg-rose-950/40 border-rose-700 text-rose-300"
                  }`}
                >
                  {orderMsg.text}
                </div>
              )}
            </div>

            <button
              type="submit"
              disabled={orderBusy || (isLiveWallet && !confirmLive)}
              className={`w-full py-2 rounded text-xs font-bold text-white disabled:opacity-50 ${
                side === "BUY" ? "bg-emerald-600 hover:bg-emerald-500" : "bg-rose-600 hover:bg-rose-500"
              }`}
            >
              {orderBusy ? "Executing..." : `Place Manual ${side} (${symbol})`}
            </button>
          </form>
        </div>

        {/* Computed Closed-Candle Indicators */}
        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
            Closed-Candle Technical Indicators ({interval})
          </h2>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-3 text-xs tabular-nums">
            <Metric label="EMA 9" value={formatNum(ind.ema_9, 4)} />
            <Metric label="EMA 21" value={formatNum(ind.ema_21, 4)} />
            <Metric label="EMA 50" value={formatNum(ind.ema_50, 4)} />
            <Metric label="RSI 14" value={formatNum(ind.rsi_14, 2)} />
            <Metric label="MACD Hist" value={formatNum(ind.macd_hist, 4)} />
            <Metric label="ATR 14" value={`${formatNum(ind.atr_14, 4)} (${formatNum(ind.atr_pct, 2)}%)`} />
            <Metric label="Volume Ratio" value={`${formatNum(ind.volume_ratio, 2)}x`} />
            <Metric label="Support" value={formatNum(ind.support, 4)} />
            <Metric label="Resistance" value={formatNum(ind.resistance, 4)} />
            <Metric label="Candle" value={ind.candle_direction || "-"} />
          </div>
        </div>

        {/* All-Market Top Scalping Scanner */}
        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                All-Market Scalping Scanner (Top Binance USDT Setups)
              </h2>
              <p className="text-[11px] text-slate-500">
                Tap any coin to inspect its chart, or let your enabled AI(s) evaluate the #1 best setup.
              </p>
            </div>
            <div className="flex gap-2">
              <button
                onClick={loadScanner}
                disabled={scanning}
                className="px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
              >
                {scanning ? "Scanning..." : "Refresh Scan"}
              </button>
              <button
                onClick={evaluateBest}
                className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
              >
                AI Evaluate #1 Best Setup
              </button>
            </div>
          </div>

          {evalMsg && (
            <div className="p-2.5 rounded bg-[#090d14] border border-slate-700 text-xs text-slate-200">{evalMsg}</div>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left tabular-nums">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-3">Pair</th>
                  <th className="py-2 pr-3">Price</th>
                  <th className="py-2 pr-3">24h %</th>
                  <th className="py-2 pr-3">RSI(14)</th>
                  <th className="py-2 pr-3">Vol Ratio</th>
                  <th className="py-2 pr-3">Bias</th>
                  <th className="py-2">Score</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {scanner.map((c) => (
                  <tr
                    key={c.symbol}
                    onClick={() => setSymbol(c.symbol)}
                    className="cursor-pointer hover:bg-slate-800/40"
                  >
                    <td className="py-2 pr-3 font-semibold text-emerald-400">{c.symbol}</td>
                    <td className="py-2 pr-3">${formatNum(c.price, 4)}</td>
                    <td className={`py-2 pr-3 ${c.change_24h_pct >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                      {formatNum(c.change_24h_pct, 2)}%
                    </td>
                    <td className="py-2 pr-3">{formatNum(c.rsi_14, 1)}</td>
                    <td className="py-2 pr-3">{formatNum(c.volume_ratio, 2)}x</td>
                    <td className="py-2 pr-3">{c.setup_bias}</td>
                    <td className="py-2 font-semibold text-slate-100">{c.score}/105</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </AppShell>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="p-2.5 rounded bg-[#090d14] border border-slate-800">
      <div className="text-[11px] text-slate-500">{label}</div>
      <div className="text-xs font-semibold text-slate-100 mt-0.5">{value}</div>
    </div>
  );
}
