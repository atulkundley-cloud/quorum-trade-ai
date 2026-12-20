"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch, formatINR, formatNum, getToken } from "@/lib/api";

export default function AnalyticsPage() {
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiFetch("/api/analytics/summary").then(setData).catch(() => {});
  }, []);

  const downloadCsv = async () => {
    const csvText = await apiFetch<string>("/api/analytics/export.csv");
    const blob = new Blob([csvText], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "quorumtrade_trades.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <AppShell title="Performance Analytics & Reports">
      <div className="space-y-5">
        <div className="flex justify-end">
          <button onClick={downloadCsv} className="px-4 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white">
            Export CSV Report
          </button>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Stat label="Total Trades" value={String(data?.total_trades ?? 0)} />
          <Stat label="Win Rate" value={`${formatNum(data?.win_rate_pct, 1)}%`} />
          <Stat label="Total Net P&L" value={formatINR(data?.total_net_pnl_inr)} />
          <Stat label="Total Fees Paid" value={formatINR(data?.total_fees_inr)} />
          <Stat label="Avg Winning Trade" value={formatINR(data?.avg_profit_inr)} />
          <Stat label="Avg Losing Trade" value={formatINR(data?.avg_loss_inr)} />
          <Stat label="Profit Factor" value={formatNum(data?.profit_factor, 2)} />
        </div>

        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">Pair-Wise Performance</h2>
          <table className="w-full text-xs text-left tabular-nums">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr>
                <th className="py-2 pr-3">Symbol</th>
                <th className="py-2 pr-3">Trades</th>
                <th className="py-2 pr-3">Wins</th>
                <th className="py-2 pr-3">Fees (₹)</th>
                <th className="py-2">Net P&L (₹)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {(data?.pair_performance || []).map((p: any) => (
                <tr key={p.symbol}>
                  <td className="py-2 pr-3 font-semibold">{p.symbol}</td>
                  <td className="py-2 pr-3">{p.trades}</td>
                  <td className="py-2 pr-3">{p.wins}</td>
                  <td className="py-2 pr-3">{formatINR(p.fees_inr)}</td>
                  <td className={`py-2 font-semibold ${p.net_pnl_inr >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                    {formatINR(p.net_pnl_inr)}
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

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-3">
      <div className="text-[11px] text-slate-400">{label}</div>
      <div className="text-sm font-semibold tabular-nums mt-1 text-slate-100">{value}</div>
    </div>
  );
}
