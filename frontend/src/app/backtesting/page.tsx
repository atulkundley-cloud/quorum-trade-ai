"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import SymbolPicker from "@/components/SymbolPicker";
import { apiFetch, formatINR, formatNum } from "@/lib/api";

export default function BacktestingPage() {
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [timeframe, setTimeframe] = useState("1m");
  const [limit, setLimit] = useState(300);
  const [capital, setCapital] = useState(10000);
  const [running, setRunning] = useState(false);
  const [results, setResults] = useState<any[]>([]);
  const [error, setError] = useState("");

  const load = () => {
    apiFetch("/api/backtest/results").then(setResults).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const runBacktest = async (e: React.FormEvent) => {
    e.preventDefault();
    setRunning(true);
    setError("");
    try {
      await apiFetch("/api/backtest/run", {
        method: "POST",
        body: JSON.stringify({
          symbol,
          timeframe,
          limit: Number(limit),
          initial_capital_inr: Number(capital),
          fee_pct: 0.1,
          slippage_pct: 0.05,
          simulate_unanimous_ai: true,
        }),
      });
      load();
    } catch (err: any) {
      setError(err.message || "Backtest failed");
    } finally {
      setRunning(false);
    }
  };

  return (
    <AppShell title="Historical Backtesting (Zero Look-Ahead Bias)">
      <div className="space-y-5">
        <form onSubmit={runBacktest} className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 flex flex-wrap items-end gap-4 text-xs">
          <div>
            <label className="block text-slate-400 mb-1">Symbol (Any Binance Pair)</label>
            <SymbolPicker value={symbol} onChange={setSymbol} />
          </div>
          <div>
            <label className="block text-slate-400 mb-1">Timeframe</label>
            <select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} className="px-3 py-1.5 rounded bg-[#090d14] border border-slate-700 text-slate-100">
              <option value="1m">1m</option>
              <option value="5m">5m</option>
              <option value="15m">15m</option>
            </select>
          </div>
          <div>
            <label className="block text-slate-400 mb-1">Historical Candles</label>
            <input type="number" min={100} max={1000} value={limit} onChange={(e) => setLimit(Number(e.target.value))} className="w-28 px-3 py-1.5 rounded bg-[#090d14] border border-slate-700 text-slate-100" />
          </div>
          <div>
            <label className="block text-slate-400 mb-1">Initial Capital (₹)</label>
            <input type="number" min={1000} value={capital} onChange={(e) => setCapital(Number(e.target.value))} className="w-32 px-3 py-1.5 rounded bg-[#090d14] border border-slate-700 text-slate-100" />
          </div>
          <button type="submit" disabled={running} className="px-4 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 font-semibold text-white disabled:opacity-50">
            {running ? "Running Backtest..." : "Run Backtest"}
          </button>
        </form>

        {error && <div className="p-3 rounded bg-rose-950/60 border border-rose-800 text-xs text-rose-300">{error}</div>}

        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 overflow-x-auto">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">Backtest Runs</h2>
          <table className="w-full text-xs text-left tabular-nums">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr>
                <th className="py-2 pr-3">Date</th>
                <th className="py-2 pr-3">Pair</th>
                <th className="py-2 pr-3">TF</th>
                <th className="py-2 pr-3">Trades (W/L)</th>
                <th className="py-2 pr-3">Win Rate</th>
                <th className="py-2 pr-3">Max DD</th>
                <th className="py-2 pr-3">Profit Factor</th>
                <th className="py-2 pr-3">Fees (₹)</th>
                <th className="py-2">Net P&L (₹)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {results.map((r) => (
                <tr key={r.id}>
                  <td className="py-2 pr-3 text-slate-400">{new Date(r.created_at).toLocaleString()}</td>
                  <td className="py-2 pr-3 font-semibold">{r.symbol}</td>
                  <td className="py-2 pr-3">{r.timeframe}</td>
                  <td className="py-2 pr-3">{r.total_trades} ({r.winning_trades}/{r.losing_trades})</td>
                  <td className="py-2 pr-3">{formatNum(r.win_rate, 1)}%</td>
                  <td className="py-2 pr-3 text-rose-400">{formatNum(r.max_drawdown_pct, 2)}%</td>
                  <td className="py-2 pr-3">{formatNum(r.profit_factor, 2)}</td>
                  <td className="py-2 pr-3">{formatINR(r.total_fees_inr)}</td>
                  <td className={`py-2 font-semibold ${r.net_pnl_inr >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                    {formatINR(r.net_pnl_inr)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
