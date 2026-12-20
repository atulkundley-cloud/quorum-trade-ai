"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import { apiFetch, formatINR, formatNum } from "@/lib/api";

export default function TradeHistoryPage() {
  const [trades, setTrades] = useState<any[]>([]);
  const [openPositions, setOpenPositions] = useState<any[]>([]);
  const [modeFilter, setModeFilter] = useState("ALL");

  useEffect(() => {
    apiFetch(`/api/trades?mode=${modeFilter}`).then(setTrades).catch(() => {});
    apiFetch("/api/positions?status=OPEN").then(setOpenPositions).catch(() => {});
  }, [modeFilter]);

  return (
    <AppShell title="Completed Trade History">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-xs">
            {["ALL", "PAPER", "LIVE"].map((m) => (
              <button
                key={m}
                onClick={() => setModeFilter(m)}
                className={`px-3 py-1 rounded border font-semibold ${
                  modeFilter === m
                    ? "border-emerald-600 bg-emerald-950/60 text-emerald-300"
                    : "border-slate-700 bg-[#0d131d] text-slate-400 hover:text-white"
                }`}
              >
                {m === "ALL" ? "All Modes" : m}
              </button>
            ))}
          </div>
          {openPositions.length > 0 && (
            <Link href="/positions" className="text-xs text-emerald-400 hover:underline">
              {openPositions.length} active open position(s) →
            </Link>
          )}
        </div>

        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 overflow-x-auto">
        <table className="w-full text-xs text-left tabular-nums">
          <thead className="text-slate-400 border-b border-slate-800">
            <tr>
              <th className="py-2 pr-3">ID</th>
              <th className="py-2 pr-3">Mode</th>
              <th className="py-2 pr-3">Pair</th>
              <th className="py-2 pr-3">Qty</th>
              <th className="py-2 pr-3">Entry</th>
              <th className="py-2 pr-3">Exit</th>
              <th className="py-2 pr-3">Fees (₹)</th>
              <th className="py-2 pr-3">Net P&L (₹)</th>
              <th className="py-2 pr-3">R</th>
              <th className="py-2">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {trades.length === 0 && (
              <tr>
                <td colSpan={10} className="py-6 text-center text-slate-500">No completed trades recorded yet.</td>
              </tr>
            )}
            {trades.map((t) => (
              <tr key={t.id} className="hover:bg-slate-800/30">
                <td className="py-2 pr-3">
                  <Link href={`/trades/${t.id}`} className="text-emerald-400 hover:underline">
                    #{t.id}
                  </Link>
                </td>
                <td className="py-2 pr-3">{t.mode}</td>
                <td className="py-2 pr-3 font-semibold text-slate-100">{t.symbol}</td>
                <td className="py-2 pr-3">{formatNum(t.quantity, 6)}</td>
                <td className="py-2 pr-3">{formatNum(t.entry_price, 4)}</td>
                <td className="py-2 pr-3">{formatNum(t.exit_price, 4)}</td>
                <td className="py-2 pr-3">{formatINR(t.fees_inr)}</td>
                <td className={`py-2 pr-3 font-semibold ${t.net_pnl_inr >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {formatINR(t.net_pnl_inr)}
                </td>
                <td className="py-2 pr-3">{formatNum(t.r_multiple, 2)}R</td>
                <td className="py-2 text-slate-300">{t.execution_status}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </div>
    </AppShell>
  );
}
