"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Cpu, Loader2, ShieldCheck, Sparkles, X } from "lucide-react";
import SymbolPicker from "@/components/SymbolPicker";
import { apiFetch, formatINR, formatNum } from "@/lib/api";

export default function QuickAIRecommendModal({
  open,
  initialSymbol = "BTCUSDT",
  initialTimeframe = "1m",
  autoRun = false,
  onClose,
  onTradeExecuted,
}: {
  open: boolean;
  initialSymbol?: string;
  initialTimeframe?: "1m" | "3m" | "5m" | "15m";
  autoRun?: boolean;
  onClose: () => void;
  onTradeExecuted?: () => void;
}) {
  const [symbol, setSymbol] = useState(initialSymbol);
  const [timeframe, setTimeframe] = useState<"1m" | "3m" | "5m" | "15m">(initialTimeframe);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState("");
  const [execAmountInr, setExecAmountInr] = useState("1000");
  const [confirmExec, setConfirmExec] = useState(false);
  const [execBusy, setExecBusy] = useState(false);
  const [execMsg, setExecMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const inFlightRef = useRef(false);

  useEffect(() => {
    if (!open) return;
    setSymbol(initialSymbol);
    setTimeframe(initialTimeframe);
    setError("");
    setExecMsg(null);
    setConfirmExec(false);
    if (autoRun) {
      runAnalyze(initialSymbol, initialTimeframe);
    } else {
      setResult(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialSymbol, initialTimeframe, autoRun]);

  const runAnalyze = async (targetSym = symbol, targetTf = timeframe) => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setLoading(true);
    setError("");
    setResult(null);
    setExecMsg(null);
    setConfirmExec(false);
    try {
      const res = await apiFetch("/api/ai/quick-recommend", {
        method: "POST",
        body: JSON.stringify({ symbol: targetSym, timeframe: targetTf }),
      });
      setResult(res);
    } catch (err: any) {
      setError(err.message || "Quick AI recommendation failed.");
    } finally {
      setLoading(false);
      inFlightRef.current = false;
    }
  };

  const executeTrade = async () => {
    if (!result || !result.can_execute || !confirmExec) return;
    setExecBusy(true);
    setExecMsg(null);
    try {
      const res = await apiFetch("/api/manual/order", {
        method: "POST",
        body: JSON.stringify({
          symbol: result.symbol,
          side: result.final_recommendation,
          amount_inr: parseFloat(execAmountInr) || 1000,
          stop_loss: result.stop_loss,
          take_profit: result.target_1,
          confirm_live: true,
        }),
      });
      setExecMsg({
        ok: true,
        text: `${res.mode} ${result.final_recommendation} executed for ${result.symbol} @ $${formatNum(
          res.entry_price ?? res.avg_price ?? result.current_price,
          4
        )}`,
      });
      onTradeExecuted?.();
    } catch (err: any) {
      setExecMsg({ ok: false, text: err.message || "Trade execution failed." });
    } finally {
      setExecBusy(false);
    }
  };

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-3 sm:p-4">
      <div className="bg-[#0d131d] border border-[#29415b] rounded-2xl max-w-3xl w-full p-4 sm:p-6 space-y-4 max-h-[92vh] overflow-y-auto shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-widest text-[#54f0bd]">
              <Sparkles className="w-3.5 h-3.5" /> Quick AI Scalping Recommendation
            </div>
            <h2 className="text-base sm:text-lg font-bold text-[#edf5ff] mt-0.5">
              Unanimous Multi-AI + Strategy + Risk Analysis
            </h2>
            <p className="text-[11px] text-[#8294ad]">
              Read-only recommendation. Never places an order automatically without your explicit Execute Trade confirmation.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg bg-[#14243a] border border-[#2a405c] text-[#8294ad] hover:text-white"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Instrument & Timeframe Selector */}
        <div className="flex flex-wrap items-center gap-2.5 bg-[#090d14] border border-[#25364d] rounded-xl p-3">
          <SymbolPicker value={symbol} onChange={setSymbol} />
          <div className="flex items-center gap-1">
            {(["1m", "3m", "5m", "15m"] as const).map((tf) => (
              <button
                key={tf}
                type="button"
                onClick={() => setTimeframe(tf)}
                className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold border transition-colors ${
                  timeframe === tf
                    ? "border-[#54f0bd]/60 bg-[#123b34]/70 text-[#54f0bd]"
                    : "border-[#29415b] bg-[#101e30] text-[#8294ad] hover:text-white"
                }`}
              >
                {tf.toUpperCase()}
              </button>
            ))}
          </div>
          <button
            type="button"
            disabled={loading}
            onClick={() => runAnalyze()}
            className="ml-auto inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-gradient-to-r from-[#1e9d87] to-[#287fc5] text-xs font-semibold text-white disabled:opacity-50"
          >
            {loading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Cpu className="w-3.5 h-3.5" />}
            {loading ? "Analyzing Across AIs..." : "Run Quick AI Analysis"}
          </button>
        </div>

        {loading && (
          <div className="p-6 rounded-xl bg-[#090d14] border border-[#25364d] text-center space-y-2">
            <Loader2 className="w-7 h-7 text-[#54f0bd] animate-spin mx-auto" />
            <div className="text-xs font-semibold text-[#edf5ff]">
              Fetching fresh {symbol} ({timeframe}) candles &amp; querying all enabled AI models in parallel...
            </div>
            <div className="text-[11px] text-[#8294ad]">
              Enforcing strict unanimous consensus + deterministic Strategy &amp; Risk Engine checks.
            </div>
          </div>
        )}

        {error && (
          <div className="p-3 rounded-lg bg-rose-950/40 border border-rose-800 text-xs text-rose-300">{error}</div>
        )}

        {result && !loading && (
          <div className="space-y-4">
            {/* Final Recommendation Banner */}
            <div
              className={`rounded-xl border p-4 flex flex-wrap items-center justify-between gap-3 ${
                result.final_recommendation === "BUY"
                  ? "bg-emerald-950/30 border-emerald-700/70"
                  : result.final_recommendation === "SELL"
                  ? "bg-rose-950/30 border-rose-700/70"
                  : "bg-[#090d14] border-[#29415b]"
              }`}
            >
              <div>
                <div className="text-[10px] uppercase tracking-wider text-[#8294ad]">
                  Final Recommendation · {result.symbol} ({result.timeframe}) · Freshness {result.data_freshness_seconds}s
                </div>
                <div className="flex items-center gap-2.5 mt-1">
                  <span
                    className={`text-xl font-bold ${
                      result.final_recommendation === "BUY"
                        ? "text-[#54f0bd]"
                        : result.final_recommendation === "SELL"
                        ? "text-[#ff718e]"
                        : "text-[#f8c66b]"
                    }`}
                  >
                    {result.final_recommendation}
                  </span>
                  <span className="text-xs px-2 py-0.5 rounded-full bg-[#101e30] border border-[#29415b] text-[#cfe0f4]">
                    {result.agreement_count}/{result.enabled_count} AI Consensus
                  </span>
                  <span className="text-xs text-[#8294ad]">
                    {formatINR(result.current_price * (result.usdinr_rate || 92.31))} (${formatNum(result.current_price, 4)})
                  </span>
                </div>
                <div className="text-xs text-[#cfe0f4] mt-1.5">{result.explanation}</div>
              </div>
              <div className="text-right text-[11px] text-[#8294ad]">
                <div>Trend: <strong className="text-[#edf5ff]">{result.market_trend}</strong></div>
                <div>Vol Ratio: <strong className="text-[#edf5ff]">{formatNum(result.volume_ratio, 2)}x</strong></div>
                <div>Volatility: <strong className="text-[#edf5ff]">{formatNum(result.volatility_pct, 3)}%</strong></div>
              </div>
            </div>

            {/* Entry / SL / Targets / Support-Resistance */}
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs tabular-nums">
              <div className="bg-[#090d14] border border-[#25364d] rounded-lg p-2.5">
                <div className="text-[10px] text-[#8294ad]">Entry Range</div>
                <div className="font-semibold text-[#edf5ff] mt-0.5">
                  ${formatNum(result.suggested_entry_low, 4)} - ${formatNum(result.suggested_entry_high, 4)}
                </div>
              </div>
              <div className="bg-[#090d14] border border-[#25364d] rounded-lg p-2.5">
                <div className="text-[10px] text-[#8294ad]">Stop-Loss</div>
                <div className="font-semibold text-[#ff718e] mt-0.5">${formatNum(result.stop_loss, 4)}</div>
              </div>
              <div className="bg-[#090d14] border border-[#25364d] rounded-lg p-2.5">
                <div className="text-[10px] text-[#8294ad]">Target 1 / Target 2</div>
                <div className="font-semibold text-[#54f0bd] mt-0.5">
                  ${formatNum(result.target_1, 4)} / ${formatNum(result.target_2, 4)}
                </div>
              </div>
              <div className="bg-[#090d14] border border-[#25364d] rounded-lg p-2.5">
                <div className="text-[10px] text-[#8294ad]">Net R:R Ratio</div>
                <div className="font-semibold text-[#edf5ff] mt-0.5">{formatNum(result.risk_to_reward_ratio, 2)}R</div>
              </div>
              <div className="bg-[#090d14] border border-[#25364d] rounded-lg p-2.5">
                <div className="text-[10px] text-[#8294ad]">Support / Resistance</div>
                <div className="font-semibold text-[#cfe0f4] mt-0.5">
                  ${formatNum(result.support, 2)} / ${formatNum(result.resistance, 2)}
                </div>
              </div>
            </div>

            {/* Individual AI Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {(result.individual_decisions || []).map((ai: any) => (
                <div key={ai.provider_key} className="bg-[#090d14] border border-[#25364d] rounded-lg p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-bold uppercase text-[#edf5ff]">{ai.provider_key}</span>
                    <span
                      className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                        ai.decision === "BUY"
                          ? "bg-emerald-950 text-emerald-300"
                          : ai.decision === "SELL"
                          ? "bg-rose-950 text-rose-300"
                          : "bg-slate-800 text-slate-300"
                      }`}
                    >
                      {ai.decision} ({formatNum(ai.confidence, 0)}%)
                    </span>
                  </div>
                  <div className="text-[10px] text-[#8294ad]">
                    {ai.model_name} · {formatNum(ai.response_time_ms, 0)} ms
                  </div>
                  <div className="text-[11px] text-[#cfe0f4] line-clamp-2">{ai.reasoning}</div>
                </div>
              ))}
            </div>

            {/* Separate Actions: View Recommendation vs Execute Trade (with explicit confirmation) */}
            <div className="bg-[#090d14] border border-[#25364d] rounded-xl p-3 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Link
                  href="/ai-monitor"
                  onClick={onClose}
                  className="px-3.5 py-2 rounded-lg border border-[#2a405c] bg-[#14243a] text-xs font-semibold text-[#cfe0f4] hover:border-[#54f0bd]"
                >
                  View Recommendation History →
                </Link>

                {result.can_execute ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="number"
                      min="1"
                      value={execAmountInr}
                      onChange={(e) => setExecAmountInr(e.target.value)}
                      className="w-24 px-2.5 py-1.5 rounded-lg bg-[#0d131d] border border-[#29415b] text-xs text-[#edf5ff]"
                      placeholder="₹ INR"
                    />
                    <label className="flex items-center gap-1.5 text-[11px] text-[#f8c66b]">
                      <input
                        type="checkbox"
                        checked={confirmExec}
                        onChange={(e) => setConfirmExec(e.target.checked)}
                      />
                      Confirm Execute
                    </label>
                    <button
                      type="button"
                      disabled={!confirmExec || execBusy}
                      onClick={executeTrade}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-bold text-white disabled:opacity-50"
                    >
                      <ShieldCheck className="w-3.5 h-3.5" />
                      {execBusy ? "Executing..." : `Execute ${result.final_recommendation} Trade`}
                    </button>
                  </div>
                ) : (
                  <span className="text-[11px] text-[#8294ad]">
                    Execute Trade disabled (consensus/risk returned NO_TRADE).
                  </span>
                )}
              </div>

              {execMsg && (
                <div
                  className={`p-2 rounded text-xs border ${
                    execMsg.ok
                      ? "bg-emerald-950/40 border-emerald-700 text-emerald-300"
                      : "bg-rose-950/40 border-rose-700 text-rose-300"
                  }`}
                >
                  {execMsg.text}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
