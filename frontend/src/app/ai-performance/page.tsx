"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch, formatNum } from "@/lib/api";

export default function AIPerformancePage() {
  const [stats, setStats] = useState<any[]>([]);

  useEffect(() => {
    apiFetch("/api/ai/performance").then(setStats).catch(() => {});
  }, []);

  return (
    <AppShell title="Independent AI Performance Tracking">
      <div className="space-y-4">
        <p className="text-xs text-slate-400">
          Tracks historical predictions, API latency, error counts, and realised outcomes for each AI model. Weights are never auto-adjusted; unanimous 4/4 consensus is strictly enforced.
        </p>

        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 overflow-x-auto">
          <table className="w-full text-xs text-left tabular-nums">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr>
                <th className="py-2 pr-3">AI Provider</th>
                <th className="py-2 pr-3">Analyses</th>
                <th className="py-2 pr-3">BUY</th>
                <th className="py-2 pr-3">SELL</th>
                <th className="py-2 pr-3">NO TRADE</th>
                <th className="py-2 pr-3">Errors</th>
                <th className="py-2 pr-3">Avg Latency</th>
                <th className="py-2">Realised Win Rate</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {stats.map((s) => (
                <tr key={s.provider_key}>
                  <td className="py-2 pr-3 font-semibold text-slate-100">{s.display_name}</td>
                  <td className="py-2 pr-3">{s.total_analyses}</td>
                  <td className="py-2 pr-3 text-emerald-400">{s.buy_count}</td>
                  <td className="py-2 pr-3 text-rose-400">{s.sell_count}</td>
                  <td className="py-2 pr-3 text-slate-400">{s.no_trade_count}</td>
                  <td className="py-2 pr-3 text-amber-400">{s.error_count}</td>
                  <td className="py-2 pr-3">{formatNum(s.avg_latency_ms, 0)} ms</td>
                  <td className="py-2">{formatNum(s.realised_win_rate_pct, 1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
