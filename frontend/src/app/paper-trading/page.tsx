"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch, formatINR, formatNum } from "@/lib/api";

export default function PaperTradingPage() {
  const [paper, setPaper] = useState<any>(null);
  const [trades, setTrades] = useState<any[]>([]);
  const [fundAction, setFundAction] = useState<"ADD" | "WITHDRAW">("ADD");
  const [fundCurrency, setFundCurrency] = useState<"INR" | "USDT">("INR");
  const [fundAmount, setFundAmount] = useState("10000");
  const [fundBusy, setFundBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const load = () => {
    apiFetch("/api/paper/status").then(setPaper).catch(() => {});
    apiFetch("/api/trades?mode=PAPER").then(setTrades).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const resetAccount = async () => {
    if (!confirm("Reset Paper Trading balance to your configured Trading Capital (INR)?")) return;
    setErr("");
    const res = await apiFetch("/api/paper/reset", { method: "POST" });
    setMsg(`Paper balance reset to ₹${res.inr_equivalent} (${res.usdt_balance} USDT).`);
    load();
  };

  const submitFunds = async (e: React.FormEvent) => {
    e.preventDefault();
    setFundBusy(true);
    setMsg("");
    setErr("");
    try {
      const res = await apiFetch("/api/paper/funds", {
        method: "POST",
        body: JSON.stringify({
          action: fundAction,
          amount: parseFloat(fundAmount) || 0,
          currency: fundCurrency,
        }),
      });
      setMsg(
        `${fundAction === "ADD" ? "Added" : "Withdrew"} ${fundAmount} ${fundCurrency}. New Demo Balance: ${formatINR(
          res.inr_equivalent
        )} (${formatNum(res.usdt_balance, 4)} USDT)`
      );
      load();
    } catch (e: any) {
      setErr(e.message || "Failed to update Demo funds.");
    } finally {
      setFundBusy(false);
    }
  };

  return (
    <AppShell title="Paper Trading Simulator (Demo Wallet)">
      <div className="space-y-4">
        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 text-xs flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="font-semibold text-slate-100">Paper Trading Mode (Default Safe Mode)</div>
            <p className="text-slate-400">
              Uses live market data, AI consensus, and Risk Engine with simulated Spot fills (0.10% fee + 0.05% slippage).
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
        {err && <div className="p-3 rounded bg-rose-950/40 border border-rose-800 text-xs text-rose-300">{err}</div>}

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-3">
            <div className="text-[11px] text-slate-400">Demo Balance (INR Eq.)</div>
            <div className="text-sm font-semibold tabular-nums mt-1">{formatINR(paper?.inr_equivalent)}</div>
            <div className="text-[10px] text-slate-500 mt-0.5 tabular-nums">{formatNum(paper?.usdt_balance, 4)} USDT</div>
          </div>
          <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-3">
            <div className="text-[11px] text-slate-400">Realised P&amp;L</div>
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

        {/* Add / Withdraw Demo Funds */}
        <form onSubmit={submitFunds} className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-3 max-w-xl">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
              Demo Wallet — Add / Withdraw Funds
            </h2>
            <div className="flex gap-1 text-xs">
              <button
                type="button"
                onClick={() => setFundAction("ADD")}
                className={`px-3 py-1 rounded font-semibold ${
                  fundAction === "ADD" ? "bg-emerald-600 text-white" : "bg-[#090d14] text-slate-400 border border-slate-800"
                }`}
              >
                + Add Funds
              </button>
              <button
                type="button"
                onClick={() => setFundAction("WITHDRAW")}
                className={`px-3 py-1 rounded font-semibold ${
                  fundAction === "WITHDRAW" ? "bg-rose-600 text-white" : "bg-[#090d14] text-slate-400 border border-slate-800"
                }`}
              >
                - Withdraw
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div>
              <label className="block text-slate-400 mb-1">Currency</label>
              <select
                value={fundCurrency}
                onChange={(e) => setFundCurrency(e.target.value as "INR" | "USDT")}
                className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
              >
                <option value="INR">INR (₹) — Default</option>
                <option value="USDT">USDT ($)</option>
              </select>
            </div>
            <div className="sm:col-span-2">
              <label className="block text-slate-400 mb-1">Amount ({fundCurrency})</label>
              <input
                type="number"
                min="1"
                step="any"
                required
                value={fundAmount}
                onChange={(e) => setFundAmount(e.target.value)}
                className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
              />
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5 text-[11px]">
            {(fundCurrency === "INR" ? ["1000", "5000", "10000", "50000"] : ["10", "50", "100", "500"]).map((amt) => (
              <button
                key={amt}
                type="button"
                onClick={() => setFundAmount(amt)}
                className="px-2.5 py-1 rounded bg-[#090d14] border border-slate-800 text-slate-300 hover:border-emerald-500"
              >
                {fundCurrency === "INR" ? `₹${amt}` : `${amt} USDT`}
              </button>
            ))}
          </div>

          <button
            type="submit"
            disabled={fundBusy}
            className={`px-4 py-2 rounded text-xs font-bold text-white disabled:opacity-50 ${
              fundAction === "ADD" ? "bg-emerald-600 hover:bg-emerald-500" : "bg-rose-600 hover:bg-rose-500"
            }`}
          >
            {fundBusy
              ? "Updating..."
              : `${fundAction === "ADD" ? "Add" : "Withdraw"} ${fundAmount} ${fundCurrency} ${
                  fundAction === "ADD" ? "to" : "from"
                } Demo Wallet`}
          </button>
        </form>
      </div>
    </AppShell>
  );
}
