"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch, formatINR, formatNum } from "@/lib/api";

export default function PaperTradingPage() {
  const [paper, setPaper] = useState<any>(null);
  const [trades, setTrades] = useState<any[]>([]);
  const [msg, setMsg] = useState("");

  const load = () => {
    apiFetch("/api/paper/status").then(setPaper).catch(() => {});
    apiFetch("/api/trades").then((t) => setTrades(t.filter((x: any) => x.mode === "PAPER"))).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const resetAccount = async () => {
    if (!confirm("Reset Paper Trading balance to your configured Trading Capital (INR)?")) return;
    const res = await apiFetch("/api/paper/reset", { method: "POST" });
    setMsg(`Paper balance reset to ₹${res.inr_equivalent} (${res.usdt_balance} USDT).`);
    load();
  };

  return (
    <AppShell title="Paper Trading Simulator">
      <div className="space-y-4">
        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 text-xs flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="font-semibold text-slate-100">Paper Trading Mode (Default Safe Mode)</div>
            <p className="text-slate-400">
              Uses live Binance market data, full 4/4 AI consensus, and full independent Risk Engine with simulated Spot fills (0.10% fee + 0.05% slippage).
            </p>
          </div>
          <button
            onClick={resetAccount}
            className="px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200"
          >
            Reset Paper Balance
          </button>
        </div>

        {msg && <div className="p-3 rounded bg-emerald-950/40 border border-emerald-800 text-xs text-emerald-300">{msg}</div>}

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-3">
            <div className="text-[11px] text-slate-400">Paper Balance (INR Eq.)</div>
            <div className="text-sm font-semibold tabular-nums mt-1">{formatINR(paper?.inr_equivalent)}</div>
            <div className="text-[10px] text-slate-500 mt-0.5 tabular-nums">{formatNum(paper?.usdt_balance, 4)} USDT</div>
          </div>
          <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-3">
            <div className="text-[11px] text-slate-400">Realised P&L</div>
            <div className={`text-sm font-semibold tabular-nums mt-1 ${(paper?.realised_pnl_inr ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
              {formatINR(paper?.realised_pnl_inr)}
            </div>
          </div>
          <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-3">
            <div className="text-[11px] text-slate-400">Simulated Fees Paid</div>
            <div className="text-sm font-semibold tabular-nums mt-1">{formatINR(paper?.fees_paid_inr)}</div>
          </div>
          <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-3">
            <div className="text-[11px] text-slate-400">Paper Trades Completed</div>
            <div className="text-sm font-semibold tabular-nums mt-1">{trades.length}</div>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
