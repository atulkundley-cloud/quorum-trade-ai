"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch, formatINR, formatNum } from "@/lib/api";

export default function ActivePositionsPage() {
  const [positions, setPositions] = useState<any[]>([]);

  const load = () => {
    apiFetch("/api/positions?status=OPEN").then(setPositions).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const closePos = async (id: number) => {
    if (!confirm("Close this open position at current market price?")) return;
    await apiFetch(`/api/positions/${id}/close`, { method: "POST" });
    load();
  };

  return (
    <AppShell title="Active Spot Positions">
      <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 overflow-x-auto">
        <table className="w-full text-xs text-left tabular-nums">
          <thead className="text-slate-400 border-b border-slate-800">
            <tr>
              <th className="py-2 pr-3">Mode</th>
              <th className="py-2 pr-3">Pair</th>
              <th className="py-2 pr-3">Qty</th>
              <th className="py-2 pr-3">Entry</th>
              <th className="py-2 pr-3">Current</th>
              <th className="py-2 pr-3">Stop-Loss</th>
              <th className="py-2 pr-3">Take-Profit</th>
              <th className="py-2 pr-3">Unrealised P&L</th>
              <th className="py-2">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {positions.length === 0 && (
              <tr>
                <td colSpan={9} className="py-6 text-center text-slate-500">No open positions.</td>
              </tr>
            )}
            {positions.map((p) => (
              <tr key={p.id}>
                <td className="py-2 pr-3">{p.mode}</td>
                <td className="py-2 pr-3 font-semibold text-slate-100">{p.symbol}</td>
                <td className="py-2 pr-3">{formatNum(p.quantity, 6)}</td>
                <td className="py-2 pr-3">{formatNum(p.entry_price, 4)}</td>
                <td className="py-2 pr-3">{formatNum(p.current_price, 4)}</td>
                <td className="py-2 pr-3 text-rose-400">{formatNum(p.stop_loss_price, 4)}</td>
                <td className="py-2 pr-3 text-emerald-400">{formatNum(p.take_profit_price, 4)}</td>
                <td className={`py-2 pr-3 font-semibold ${p.unrealised_pnl_inr >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {formatINR(p.unrealised_pnl_inr)}
                </td>
                <td className="py-2">
                  <button
                    onClick={() => closePos(p.id)}
                    className="px-2.5 py-1 rounded bg-slate-800 hover:bg-rose-700 text-slate-200 text-[11px]"
                  >
                    Close
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </AppShell>
  );
}
