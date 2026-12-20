"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch, formatNum } from "@/lib/api";

export default function OpenOrdersPage() {
  const [orders, setOrders] = useState<any[]>([]);
  const [filter, setFilter] = useState<string>("ALL");

  useEffect(() => {
    const q = filter === "ALL" ? "" : `?status=${filter}`;
    apiFetch(`/api/orders${q}`).then(setOrders).catch(() => {});
  }, [filter]);

  return (
    <AppShell title="Orders & Execution Status">
      <div className="space-y-4">
        <div className="flex flex-wrap gap-2">
          {["ALL", "NEW", "PARTIALLY_FILLED", "FILLED", "CANCELED", "FAILED"].map((st) => (
            <button
              key={st}
              onClick={() => setFilter(st)}
              className={`px-3 py-1 rounded text-xs font-medium ${
                filter === st ? "bg-emerald-700 text-white" : "bg-[#0d131d] border border-slate-800 text-slate-400"
              }`}
            >
              {st}
            </button>
          ))}
        </div>

        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 overflow-x-auto">
          <table className="w-full text-xs text-left tabular-nums">
            <thead className="text-slate-400 border-b border-slate-800">
              <tr>
                <th className="py-2 pr-3">Time</th>
                <th className="py-2 pr-3">Mode</th>
                <th className="py-2 pr-3">Pair</th>
                <th className="py-2 pr-3">Side</th>
                <th className="py-2 pr-3">Type</th>
                <th className="py-2 pr-3">Qty (Exec/Req)</th>
                <th className="py-2 pr-3">Avg Fill</th>
                <th className="py-2 pr-3">Fee</th>
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {orders.length === 0 && (
                <tr>
                  <td colSpan={9} className="py-6 text-center text-slate-500">No orders found.</td>
                </tr>
              )}
              {orders.map((o) => (
                <tr key={o.id}>
                  <td className="py-2 pr-3 text-slate-400">{new Date(o.created_at).toLocaleString()}</td>
                  <td className="py-2 pr-3">{o.mode}</td>
                  <td className="py-2 pr-3 font-semibold text-slate-100">{o.symbol}</td>
                  <td className={`py-2 pr-3 ${o.side === "BUY" ? "text-emerald-400" : "text-rose-400"}`}>{o.side}</td>
                  <td className="py-2 pr-3">{o.order_type}</td>
                  <td className="py-2 pr-3">{formatNum(o.executed_qty, 5)} / {formatNum(o.requested_qty, 5)}</td>
                  <td className="py-2 pr-3">{o.avg_fill_price ? formatNum(o.avg_fill_price, 4) : "-"}</td>
                  <td className="py-2 pr-3">{formatNum(o.commission, 5)} {o.commission_asset}</td>
                  <td className="py-2 font-medium">{o.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </AppShell>
  );
}
