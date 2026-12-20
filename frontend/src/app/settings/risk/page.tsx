"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function RiskManagementPage() {
  const [risk, setRisk] = useState<any>(null);
  const [msg, setMsg] = useState("");

  useEffect(() => {
    apiFetch("/api/settings/risk").then(setRisk).catch(() => {});
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    try {
      const updated = await apiFetch("/api/settings/risk", {
        method: "PUT",
        body: JSON.stringify(risk),
      });
      setRisk(updated);
      setMsg("Risk configuration saved. Independent Risk Engine updated.");
    } catch (err: any) {
      setMsg(`Error: ${err.message}`);
    }
  };

  if (!risk) return <AppShell title="Risk Management"><div className="text-xs text-slate-400">Loading...</div></AppShell>;

  const numField = (label: string, key: string, step = "0.1") => (
    <div>
      <label className="block text-[11px] text-slate-400 mb-1">{label}</label>
      <input
        type="number"
        step={step}
        value={risk[key]}
        onChange={(e) => setRisk({ ...risk, [key]: Number(e.target.value) })}
        className="w-full px-2.5 py-1.5 rounded bg-[#090d14] border border-slate-700 text-xs text-slate-100 tabular-nums"
      />
    </div>
  );

  return (
    <AppShell title="Independent Risk Management Engine">
      <form onSubmit={save} className="space-y-5 max-w-5xl">
        {msg && <div className="p-3 rounded bg-[#0d131d] border border-slate-700 text-xs text-slate-200">{msg}</div>}

        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">A. Capital Management (INR)</h2>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {numField("Starting Capital (₹)", "starting_capital_inr", "100")}
            {numField("Trading Capital (₹)", "trading_capital_inr", "100")}
            {numField("Max Utilisation (%)", "max_capital_utilisation_pct", "1")}
            {numField("Max Alloc / Trade (%)", "max_allocation_per_trade_pct", "1")}
          </div>
        </div>

        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">B. Loss Management</h2>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            {numField("Max Risk / Trade (%)", "max_loss_per_trade_pct", "0.1")}
            {numField("Max Daily Loss (%)", "max_daily_loss_pct", "0.5")}
            {numField("Max Weekly Loss (%)", "max_weekly_loss_pct", "0.5")}
            {numField("Max Monthly Loss (%)", "max_monthly_loss_pct", "1")}
            {numField("Max Consecutive Losses", "max_consecutive_losses", "1")}
          </div>
        </div>

        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">C. Trade & AI Thresholds</h2>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {numField("Max Trades / Day", "max_trades_per_day", "1")}
            {numField("Max Open Positions", "max_open_positions", "1")}
            {numField("Max Trades / Pair", "max_trades_per_pair", "1")}
            {numField("Cooldown (sec)", "min_time_between_trades_sec", "10")}
            {numField("Min AI Confidence (%)", "min_confidence_threshold", "1")}
            {numField("Min Reward:Risk", "min_reward_to_risk", "0.1")}
            {numField("Max Slippage (%)", "max_slippage_pct", "0.01")}
            {numField("Max Fees (%)", "max_fees_pct", "0.01")}
          </div>
        </div>

        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">D. Stop-Loss & Take-Profit</h2>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {numField("ATR SL Multiplier", "atr_stop_loss_multiplier", "0.1")}
            {numField("Trailing Stop (%)", "trailing_stop_pct", "0.1")}
            {numField("Break-Even Trigger (R)", "break_even_trigger_r", "0.1")}
          </div>
          <div className="flex flex-wrap gap-4 text-xs text-slate-300 pt-1">
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={risk.trailing_stop_enabled} onChange={(e) => setRisk({ ...risk, trailing_stop_enabled: e.target.checked })} />
              Trailing Stop-Loss
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={risk.break_even_enabled} onChange={(e) => setRisk({ ...risk, break_even_enabled: e.target.checked })} />
              Auto Break-Even
            </label>
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={risk.profit_compounding} onChange={(e) => setRisk({ ...risk, profit_compounding: e.target.checked })} />
              Profit Compounding
            </label>
          </div>
        </div>

        <button type="submit" className="px-5 py-2 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white">
          Save Risk Configuration
        </button>
      </form>
    </AppShell>
  );
}
