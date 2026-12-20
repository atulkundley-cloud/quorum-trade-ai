"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import SymbolPicker from "@/components/SymbolPicker";
import { apiFetch, formatINR, formatNum } from "@/lib/api";

export default function AIMonitorPage() {
  const [consensusList, setConsensusList] = useState<any[]>([]);
  const [analyses, setAnalyses] = useState<any[]>([]);
  const [enabledProviders, setEnabledProviders] = useState<any[]>([]);
  const [customInstr, setCustomInstr] = useState("");
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [running, setRunning] = useState(false);
  const [cycleResult, setCycleResult] = useState<any>(null);
  const [selectedConsensus, setSelectedConsensus] = useState<any>(null);

  const load = async () => {
    try {
      const [c, a, p, s] = await Promise.all([
        apiFetch("/api/ai/consensus"),
        apiFetch("/api/ai/analyses"),
        apiFetch("/api/ai/providers"),
        apiFetch("/api/settings/trading").catch(() => null),
      ]);
      setConsensusList(c);
      setAnalyses(a);
      setEnabledProviders((p || []).filter((x: any) => x.enabled));
      setCustomInstr((s?.custom_ai_instructions || "").trim());
    } catch {
      // handled
    }
  };

  useEffect(() => {
    load();
  }, []);

  const runManualCycle = async () => {
    setRunning(true);
    setCycleResult(null);
    try {
      const res = await apiFetch(`/api/ai/run-cycle/${symbol}`, { method: "POST" });
      setCycleResult(res);
      await load();
    } catch (err: any) {
      setCycleResult({ status: "ERROR", reason: err.message });
    } finally {
      setRunning(false);
    }
  };

  const latestConsensus = consensusList[0];
  const latestByProvider: Record<string, any> = {};
  for (const a of analyses) {
    if (!latestByProvider[a.provider_key]) {
      latestByProvider[a.provider_key] = a;
    }
  }

  return (
    <AppShell title="AI Decision Monitor (5/5 Unanimous Engine)">
      <div className="space-y-5">
        {/* Manual Evaluation Bar */}
        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-xs font-semibold text-slate-200">Live Unanimous Consensus Check</h2>
            <p className="text-[11px] text-slate-400">
              Showing only your enabled & authorized AI(s) ({enabledProviders.length} active). Unanimous {enabledProviders.length}/{enabledProviders.length} agreement is required to pass to Strategy & Risk.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <SymbolPicker value={symbol} onChange={setSymbol} />
            <button
              onClick={runManualCycle}
              disabled={running}
              className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white disabled:opacity-50"
            >
              {running ? "Evaluating 5 AIs..." : "Run 5-AI Cycle Now"}
            </button>
          </div>
        </div>

        {cycleResult && (
          <div className="p-3 rounded bg-[#0d131d] border border-slate-700 text-xs text-slate-200">
            Cycle Result ({cycleResult.symbol}): <span className="font-semibold">{cycleResult.status}</span> —{" "}
            {cycleResult.reason || "Executed"}
          </div>
        )}

        {customInstr && (
          <div className="p-3 rounded-lg bg-[#0d1c24] border border-[#28534d] text-xs flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="font-semibold text-[#54f0bd]">Active Shared AI Instructions: </span>
              <span className="text-[#cfe0f4]">{customInstr}</span>
            </div>
            <Link href="/ai-config" className="text-[11px] text-[#54f0bd] underline shrink-0">
              Edit in AI Config
            </Link>
          </div>
        )}

        {/* Final Consensus Panel */}
        <div
          className={`rounded-lg border p-4 ${
            latestConsensus?.unanimous
              ? "bg-emerald-950/30 border-emerald-700/60"
              : "bg-[#0d131d] border-slate-800"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-[11px] uppercase tracking-wider text-slate-400">Final Consensus Panel</div>
              <div className="text-base font-semibold text-slate-100 mt-0.5">
                {latestConsensus
                  ? `${latestConsensus.symbol}: ${latestConsensus.agreement_count}/${enabledProviders.length || 1} ${latestConsensus.final_decision} — ${
                      latestConsensus.approved_for_risk ? "APPROVED FOR RISK VALIDATION" : "REJECTED (NO TRADE)"
                    }`
                  : "No consensus recorded yet"}
              </div>
              {latestConsensus?.rejection_reason && (
                <div className="text-xs text-amber-300 mt-1">{latestConsensus.rejection_reason}</div>
              )}
            </div>
            {latestConsensus && (
              <div className="text-[11px] text-slate-400">
                {new Date(latestConsensus.created_at).toLocaleString()}
              </div>
            )}
          </div>
        </div>

        {/* Enabled & Authorized AI Cards */}
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {enabledProviders.length === 0 && (
            <div className="col-span-full p-4 rounded-lg bg-[#0d131d] border border-slate-800 text-xs text-slate-400">
              No AI providers are enabled. Go to AI Config to enable and authorize at least 1 AI provider.
            </div>
          )}
          {enabledProviders.map((prov) => {
            const key = prov.provider_key;
            const item = latestByProvider[key];
            const dec = item?.decision || "NO_TRADE";
            const badgeColor =
              dec === "BUY"
                ? "bg-emerald-950 text-emerald-300 border-emerald-700"
                : dec === "SELL"
                ? "bg-rose-950 text-rose-300 border-rose-700"
                : "bg-slate-800 text-slate-300 border-slate-700";

            return (
              <div key={key} className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-2.5">
                <div className="flex items-center justify-between">
                  <div className="text-xs font-semibold uppercase text-slate-200">{key}</div>
                  <span className={`px-2 py-0.5 rounded text-[11px] font-semibold border ${badgeColor}`}>
                    {dec}
                  </span>
                </div>
                {item ? (
                  <>
                    <div className="text-[11px] text-slate-400">
                      Model: <span className="text-slate-200">{item.model_name}</span>
                    </div>
                    <div className="grid grid-cols-2 gap-2 text-xs tabular-nums">
                      <div>
                        <span className="text-slate-500">Confidence:</span>{" "}
                        <span className="text-slate-100 font-medium">{formatNum(item.confidence, 1)}%</span>
                      </div>
                      <div>
                        <span className="text-slate-500">Latency:</span>{" "}
                        <span className="text-slate-100">{formatNum(item.response_time_ms, 0)} ms</span>
                      </div>
                      <div>
                        <span className="text-slate-500">Entry:</span>{" "}
                        <span className="text-slate-100">{item.entry_price ? formatNum(item.entry_price, 2) : "-"}</span>
                      </div>
                      <div>
                        <span className="text-slate-500">SL / TP:</span>{" "}
                        <span className="text-slate-100">
                          {item.suggested_stop_loss ? formatNum(item.suggested_stop_loss, 2) : "-"} /{" "}
                          {item.suggested_take_profit ? formatNum(item.suggested_take_profit, 2) : "-"}
                        </span>
                      </div>
                    </div>
                    <p className="text-[11px] text-slate-300 line-clamp-3">
                      {item.error_message || item.technical_analysis || "No summary"}
                    </p>
                    <div className="text-[10px] text-slate-500">
                      Status: {item.status} • {new Date(item.analysis_timestamp).toLocaleTimeString()}
                    </div>
                  </>
                ) : (
                  <div className="text-xs text-slate-500 py-4">Awaiting first analysis...</div>
                )}
              </div>
            );
          })}
        </div>

        {/* Recent Consensus History */}
        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Consensus Audit History
            </h3>
            <span className="text-[11px] text-slate-500">Click any row to view trade P&amp;L &amp; AI details</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-3">Time</th>
                  <th className="py-2 pr-3">Pair</th>
                  <th className="py-2 pr-3">Gemini</th>
                  <th className="py-2 pr-3">DeepSeek</th>
                  <th className="py-2 pr-3">OpenAI</th>
                  <th className="py-2 pr-3">Claude</th>
                  <th className="py-2 pr-3">Meta AI</th>
                  <th className="py-2 pr-3">Result</th>
                  <th className="py-2 pr-3">Execution</th>
                  <th className="py-2 pr-3">P&amp;L (₹)</th>
                  <th className="py-2">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {consensusList.map((c) => (
                  <tr
                    key={c.id}
                    onClick={() => setSelectedConsensus(c)}
                    className="cursor-pointer hover:bg-slate-800/40 transition-colors"
                  >
                    <td className="py-2 pr-3 text-slate-400">{new Date(c.created_at).toLocaleString()}</td>
                    <td className="py-2 pr-3 font-medium text-slate-100">{c.symbol}</td>
                    <td className="py-2 pr-3">{c.gemini_decision}</td>
                    <td className="py-2 pr-3">{c.deepseek_decision}</td>
                    <td className="py-2 pr-3">{c.openai_decision}</td>
                    <td className="py-2 pr-3">{c.anthropic_decision}</td>
                    <td className="py-2 pr-3">{c.meta_decision || "NO_TRADE"}</td>
                    <td className={`py-2 pr-3 font-semibold ${c.unanimous ? "text-emerald-400" : "text-amber-400"}`}>
                      {c.final_decision} ({c.agreement_count}/{enabledProviders.length || 1})
                    </td>
                    <td className="py-2 pr-3">
                      <span
                        className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                          c.execution_status === "CLOSED" || c.execution_status === "OPEN"
                            ? "bg-emerald-950 text-emerald-300 border border-emerald-700"
                            : c.approved_for_risk
                            ? "bg-amber-950 text-amber-300 border border-amber-700"
                            : "bg-slate-800 text-slate-400"
                        }`}
                      >
                        {c.execution_status || (c.approved_for_risk ? "APPROVED" : "REJECTED")}
                      </span>
                    </td>
                    <td
                      className={`py-2 pr-3 font-semibold tabular-nums ${
                        c.pnl_inr == null
                          ? "text-slate-500"
                          : c.pnl_inr >= 0
                          ? "text-emerald-400"
                          : "text-rose-400"
                      }`}
                    >
                      {c.pnl_inr != null ? (
                        <>
                          {formatINR(c.pnl_inr)}{" "}
                          <span className="text-[10px] font-normal">
                            ({c.pnl_pct >= 0 ? "+" : ""}
                            {formatNum(c.pnl_pct, 2)}%)
                          </span>
                        </>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="py-2 text-slate-400 max-w-[240px] truncate">
                      {c.execution_reason || c.rejection_reason || "Approved"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Approved Trade & Consensus Details Modal */}
        {selectedConsensus && (
          <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
            <div className="bg-[#0d131d] border border-slate-700 rounded-xl max-w-2xl w-full p-5 space-y-4 max-h-[90vh] overflow-y-auto">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-emerald-400 font-semibold">
                    Consensus #{selectedConsensus.id} • {selectedConsensus.symbol} ({selectedConsensus.timeframe})
                  </div>
                  <h3 className="text-base font-bold text-slate-100 mt-0.5">
                    {selectedConsensus.final_decision} — {selectedConsensus.execution_status || "EVALUATED"}
                  </h3>
                  <div className="text-xs text-slate-400 mt-0.5">
                    {new Date(selectedConsensus.created_at).toLocaleString()}
                  </div>
                </div>
                <button
                  onClick={() => setSelectedConsensus(null)}
                  className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-300"
                >
                  Close
                </button>
              </div>

              {/* Trade Execution & P&L Summary */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-[#090d14] border border-slate-800 rounded-lg p-3 text-xs tabular-nums">
                <div>
                  <div className="text-slate-500">Profit / Loss</div>
                  <div
                    className={`font-bold text-sm mt-0.5 ${
                      selectedConsensus.pnl_inr == null
                        ? "text-slate-300"
                        : selectedConsensus.pnl_inr >= 0
                        ? "text-emerald-400"
                        : "text-rose-400"
                    }`}
                  >
                    {selectedConsensus.pnl_inr != null ? formatINR(selectedConsensus.pnl_inr) : "No Order"}
                  </div>
                </div>
                <div>
                  <div className="text-slate-500">Entry / Exit</div>
                  <div className="font-semibold text-slate-100 mt-0.5">
                    {selectedConsensus.entry_price ? formatNum(selectedConsensus.entry_price, 4) : "—"} /{" "}
                    {selectedConsensus.exit_price ? formatNum(selectedConsensus.exit_price, 4) : "—"}
                  </div>
                </div>
                <div>
                  <div className="text-slate-500">SL / TP</div>
                  <div className="font-semibold text-slate-100 mt-0.5">
                    {selectedConsensus.stop_loss ? formatNum(selectedConsensus.stop_loss, 4) : "—"} /{" "}
                    {selectedConsensus.take_profit ? formatNum(selectedConsensus.take_profit, 4) : "—"}
                  </div>
                </div>
                <div>
                  <div className="text-slate-500">Qty / Fees</div>
                  <div className="font-semibold text-slate-100 mt-0.5">
                    {selectedConsensus.quantity ? formatNum(selectedConsensus.quantity, 6) : "—"} /{" "}
                    {selectedConsensus.fees_inr != null ? formatINR(selectedConsensus.fees_inr) : "—"}
                  </div>
                </div>
              </div>

              <div className="text-xs bg-slate-900/70 border border-slate-800 rounded-lg p-3 text-slate-300">
                <span className="font-semibold text-slate-100">Execution Note: </span>
                {selectedConsensus.execution_reason || selectedConsensus.rejection_reason || "Approved"}
              </div>

              {/* Individual AI Breakdown */}
              <div className="space-y-2">
                <div className="text-xs font-semibold text-slate-300">AI Model Breakdown</div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {(selectedConsensus.ai_analyses || []).map((a: any) => (
                    <div key={a.provider_key} className="bg-[#090d14] border border-slate-800 rounded-lg p-3 text-xs space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold uppercase text-slate-200">{a.provider_key}</span>
                        <span className="text-emerald-400 font-semibold">
                          {a.decision} ({formatNum(a.confidence, 0)}%)
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400">{a.model_name}</div>
                      <div className="text-[11px] text-slate-300">{a.technical_analysis || "No summary"}</div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                {selectedConsensus.trade_id && (
                  <Link
                    href={`/trades/${selectedConsensus.trade_id}`}
                    className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
                  >
                    Open Full Trade #{selectedConsensus.trade_id}
                  </Link>
                )}
                {!selectedConsensus.trade_id && selectedConsensus.position_id && (
                  <Link
                    href="/positions"
                    className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
                  >
                    View Active Position
                  </Link>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
