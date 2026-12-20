"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch, formatINR } from "@/lib/api";

export default function SubscriptionPage() {
  const [plans, setPlans] = useState<any[]>([]);
  const [mySub, setMySub] = useState<any>(null);
  const [msg, setMsg] = useState("");

  const load = () => {
    apiFetch("/api/subscription/plans").then(setPlans).catch(() => {});
    apiFetch("/api/subscription/me").then(setMySub).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const requestUpgrade = async (code: string) => {
    setMsg("");
    const res = await apiFetch("/api/subscription/request-upgrade", {
      method: "POST",
      body: JSON.stringify({ plan_code: code, billing_cycle: "monthly" }),
    });
    setMsg(res.message);
    load();
  };

  return (
    <AppShell title="Subscription & Plan Limits">
      <div className="space-y-5 max-w-5xl">
        <div className="nt-ai-card p-5">
          <div className="text-[10px] uppercase tracking-wider text-[#54f0bd] font-semibold">Current Active Plan</div>
          <div className="text-xl font-bold text-[#edf5ff] mt-1">{mySub?.plan?.name || "Free Demo Plan"}</div>
          <div className="text-xs text-[#8294ad] mt-1 flex flex-wrap gap-4">
            <span>Max Daily Trades: <strong className="text-[#edf5ff]">{mySub?.plan?.max_daily_trades ?? 5}</strong></span>
            <span>Max Capital: <strong className="text-[#edf5ff]">{formatINR(mySub?.plan?.max_capital_inr ?? 10000)}</strong></span>
            <span>Real Trading: <strong className={mySub?.plan?.real_trading_eligible ? "text-[#54f0bd]" : "text-[#f8c66b]"}>
              {mySub?.plan?.real_trading_eligible ? "Eligible" : "Demo Only (Upgrade Required)"}
            </strong></span>
          </div>
        </div>

        {msg && <div className="nt-card p-3 text-xs text-[#f8c66b]">{msg}</div>}

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          {plans.map((p) => {
            const isCurrent = mySub?.plan?.code === p.code;
            return (
              <div key={p.code} className="nt-card p-4 flex flex-col justify-between space-y-4">
                <div className="space-y-2">
                  <div className="text-sm font-bold text-[#edf5ff]">{p.name}</div>
                  <div className="text-xl font-bold text-[#54f0bd] tabular-nums">
                    {p.monthly_price_inr === 0 ? "Free" : `${formatINR(p.monthly_price_inr)}/mo`}
                  </div>
                  <ul className="text-[11px] text-[#8294ad] space-y-1">
                    <li>• Max Daily Trades: {p.max_daily_trades}</li>
                    <li>• Max Capital: {formatINR(p.max_capital_inr)}</li>
                    <li>• Demo Access: {p.demo_access ? "Yes" : "No"}</li>
                    <li>• Real Spot Trading: {p.real_trading_eligible ? "Yes" : "No"}</li>
                  </ul>
                </div>
                <button
                  disabled={isCurrent}
                  onClick={() => requestUpgrade(p.code)}
                  className={`w-full py-2 rounded-lg text-xs font-semibold ${
                    isCurrent
                      ? "bg-[#14243a] text-[#8294ad] border border-[#2a405c]"
                      : "bg-gradient-to-r from-[#1e9d87] to-[#287fc5] text-white"
                  }`}
                >
                  {isCurrent ? "Current Plan" : "Request Upgrade"}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </AppShell>
  );
}
