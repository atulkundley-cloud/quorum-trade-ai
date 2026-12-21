"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch, formatINR } from "@/lib/api";

export default function SuperAdminPage() {
  const [overview, setOverview] = useState<any>(null);
  const [users, setUsers] = useState<any[]>([]);
  const [globalSet, setGlobalSet] = useState<any>(null);
  const [globalAI, setGlobalAI] = useState<any[]>([]);
  const [markets, setMarkets] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");

  const loadAll = async () => {
    setError("");
    try {
      const [ov, us, gs, ga, mkts] = await Promise.all([
        apiFetch("/api/admin/overview"),
        apiFetch(`/api/admin/users?q=${encodeURIComponent(search)}`),
        apiFetch("/api/admin/global-settings"),
        apiFetch("/api/admin/global-ai").catch(() => []),
        apiFetch("/api/admin/markets").catch(() => []),
      ]);
      setOverview(ov);
      setUsers(us);
      setGlobalSet(gs);
      setGlobalAI(ga);
      setMarkets(Array.isArray(mkts) ? mkts : []);
    } catch (err: any) {
      setError(err.message || "Super Admin access required");
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const updateUser = async (id: number, body: Record<string, any>) => {
    await apiFetch(`/api/admin/users/${id}`, { method: "PUT", body: JSON.stringify(body) });
    setMsg(`Updated user #${id}`);
    loadAll();
  };

  const saveGlobal = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch("/api/admin/global-settings", {
      method: "PUT",
      body: JSON.stringify(globalSet),
    });
    setMsg("Global safety limits updated.");
    loadAll();
  };

  if (error) {
    return (
      <AppShell title="Super Admin">
        <div className="nt-card p-6 text-xs text-[#ff718e]">{error}</div>
      </AppShell>
    );
  }

  return (
    <AppShell title="Super Admin Control Plane">
      <div className="space-y-5">
        {msg && <div className="nt-card p-3 text-xs text-[#54f0bd]">{msg}</div>}

        {/* Platform Overview Stats */}
        <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3">
          <Metric label="Total Users" value={String(overview?.total_users ?? 0)} />
          <Metric label="Active / Suspended" value={`${overview?.active_users ?? 0} / ${overview?.suspended_users ?? 0}`} />
          <Metric label="Trading Now" value={String(overview?.currently_trading_users ?? 0)} />
          <Metric label="Demo / Real" value={`${overview?.demo_users ?? 0} / ${overview?.real_users ?? 0}`} />
          <Metric label="Connected Exchanges" value={String(overview?.connected_exchanges ?? 0)} />
          <Metric label="Verified Revenue" value={formatINR(overview?.platform_revenue_inr)} />
        </div>

        {/* Global Safety Limits & Kill Switch */}
        {globalSet && (
          <form onSubmit={saveGlobal} className="nt-card p-5 space-y-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-semibold text-[#edf5ff]">Global Risk Hard Limits &amp; Kill Switch</h2>
              <div className="flex items-center gap-4">
                <label className="flex items-center gap-1.5 text-[#f8c66b]">
                  <input
                    type="checkbox"
                    checked={globalSet.global_trading_paused}
                    onChange={(e) => setGlobalSet({ ...globalSet, global_trading_paused: e.target.checked })}
                  />
                  Global Pause
                </label>
                <label className="flex items-center gap-1.5 text-[#ff718e] font-semibold">
                  <input
                    type="checkbox"
                    checked={globalSet.global_kill_switch}
                    onChange={(e) => setGlobalSet({ ...globalSet, global_kill_switch: e.target.checked })}
                  />
                  GLOBAL KILL SWITCH
                </label>
              </div>
            </div>

            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <div>
                <label className="block text-[#8294ad] mb-1">Max Risk/Trade (%)</label>
                <input
                  type="number"
                  step="0.1"
                  value={globalSet.max_global_risk_per_trade_pct}
                  onChange={(e) => setGlobalSet({ ...globalSet, max_global_risk_per_trade_pct: Number(e.target.value) })}
                  className="w-full px-2.5 py-1.5 rounded bg-[#080d18] border border-[#2a3d55] text-[#edf5ff]"
                />
              </div>
              <div>
                <label className="block text-[#8294ad] mb-1">Max Daily Loss (%)</label>
                <input
                  type="number"
                  step="0.5"
                  value={globalSet.max_global_daily_loss_pct}
                  onChange={(e) => setGlobalSet({ ...globalSet, max_global_daily_loss_pct: Number(e.target.value) })}
                  className="w-full px-2.5 py-1.5 rounded bg-[#080d18] border border-[#2a3d55] text-[#edf5ff]"
                />
              </div>
              <div>
                <label className="block text-[#8294ad] mb-1">Max Concurrent Positions</label>
                <input
                  type="number"
                  value={globalSet.max_global_concurrent_positions}
                  onChange={(e) => setGlobalSet({ ...globalSet, max_global_concurrent_positions: Number(e.target.value) })}
                  className="w-full px-2.5 py-1.5 rounded bg-[#080d18] border border-[#2a3d55] text-[#edf5ff]"
                />
              </div>
              <div>
                <label className="block text-[#8294ad] mb-1">Max Daily Trades</label>
                <input
                  type="number"
                  value={globalSet.max_global_daily_trades}
                  onChange={(e) => setGlobalSet({ ...globalSet, max_global_daily_trades: Number(e.target.value) })}
                  className="w-full px-2.5 py-1.5 rounded bg-[#080d18] border border-[#2a3d55] text-[#edf5ff]"
                />
              </div>
            </div>
            <button type="submit" className="px-4 py-1.5 rounded-lg bg-gradient-to-r from-[#1e9d87] to-[#287fc5] font-semibold text-white">
              Save Global Limits
            </button>
          </form>
        )}

        {/* User Management */}
        <div className="nt-card p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[#8294ad]">
              Multi-Tenant User Management
            </h2>
            <div className="flex gap-2">
              <input
                type="text"
                placeholder="Search email or username..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="px-3 py-1.5 rounded bg-[#080d18] border border-[#2a3d55] text-xs text-[#edf5ff]"
              />
              <button onClick={loadAll} className="px-3 py-1.5 rounded bg-[#14243a] border border-[#2a405c] text-xs">
                Filter
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left tabular-nums">
              <thead className="text-[#7086a1] border-b border-[#24364d]">
                <tr>
                  <th className="py-2 pr-3">User</th>
                  <th className="py-2 pr-3">Role</th>
                  <th className="py-2 pr-3">Plan</th>
                  <th className="py-2 pr-3">Mode / Engine</th>
                  <th className="py-2 pr-3">Exchange</th>
                  <th className="py-2">Admin Controls</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1d2c42]">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-[#edf5ff]">{u.username}</div>
                      <div className="text-[10px] text-[#8294ad]">{u.email}</div>
                    </td>
                    <td className="py-2.5 pr-3">{u.role}</td>
                    <td className="py-2.5 pr-3">
                      <select
                        value={u.plan_code}
                        onChange={(e) => updateUser(u.id, { plan_code: e.target.value })}
                        className="px-2 py-1 rounded bg-[#080d18] border border-[#2a3d55] text-[11px]"
                      >
                        <option value="FREE_DEMO">Free Demo</option>
                        <option value="BASIC">Basic</option>
                        <option value="PRO">Pro</option>
                        <option value="CUSTOM">Custom</option>
                      </select>
                    </td>
                    <td className="py-2.5 pr-3">
                      {u.trading_mode} · <span className="text-[#54f0bd]">{u.bot_status}</span>
                    </td>
                    <td className="py-2.5 pr-3">{u.exchange_status}</td>
                    <td className="py-2.5 flex flex-wrap gap-1.5">
                      <button
                        onClick={() => updateUser(u.id, { is_suspended: !u.is_suspended })}
                        className={`px-2 py-1 rounded text-[10px] ${
                          u.is_suspended ? "bg-[#123b34] text-[#54f0bd]" : "bg-[#351b2a] text-[#ff9aac]"
                        }`}
                      >
                        {u.is_suspended ? "Unblock" : "Suspend"}
                      </button>
                      <button
                        onClick={() => updateUser(u.id, { real_trading_allowed: !u.real_trading_allowed })}
                        className="px-2 py-1 rounded text-[10px] bg-[#14243a] border border-[#2a405c]"
                      >
                        {u.real_trading_allowed ? "Disable Real" : "Allow Real"}
                      </button>
                      <button
                        onClick={() => updateUser(u.id, { force_stop_engine: true })}
                        className="px-2 py-1 rounded text-[10px] bg-[#351b2a] text-[#ff718e]"
                      >
                        Force Stop
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Multi-Market Management */}
        {markets.length > 0 && (
          <div className="nt-card p-5 space-y-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[#8294ad]">
              Multi-Market Platform Management
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
              {markets.map((m) => (
                <div key={m.market_type} className="p-3.5 rounded-xl bg-[#080d18] border border-[#21364f] space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-[#edf5ff]">{m.display_name}</span>
                    <button
                      type="button"
                      onClick={async () => {
                        await apiFetch(`/api/admin/markets/${m.market_type}`, {
                          method: "PUT",
                          body: JSON.stringify({ enabled: !m.enabled }),
                        });
                        setMsg(`${m.display_name} ${!m.enabled ? "enabled" : "disabled"}.`);
                        loadAll();
                      }}
                      className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                        m.enabled ? "bg-[#123b34] text-[#54f0bd]" : "bg-[#351b2a] text-[#ff718e]"
                      }`}
                    >
                      {m.enabled ? "ENABLED" : "DISABLED"}
                    </button>
                  </div>
                  <div className="text-[11px] text-[#8294ad]">Provider: {m.provider_name}</div>
                  <div className="text-[10px] text-slate-400">
                    Instruments: {(m.supported_instruments || []).join(", ")}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Global AI Health */}
        {globalAI.length > 0 && (
          <div className="nt-card p-5 space-y-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[#8294ad]">
              Global AI Provider Health &amp; Cost Tracking
            </h2>
            <div className="grid grid-cols-1 md:grid-cols-5 gap-3 text-xs">
              {globalAI.map((g) => (
                <div key={g.provider_key} className="p-3 rounded-lg bg-[#080d18] border border-[#21364f]">
                  <div className="font-semibold text-[#edf5ff]">{g.display_name}</div>
                  <div className="text-[11px] text-[#8294ad] mt-1">{g.model_name}</div>
                  <div className="text-[10px] text-[#54f0bd] mt-1">
                    {g.status} · Calls: {g.total_calls}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="nt-card p-3">
      <div className="text-[10px] text-[#8294ad]">{label}</div>
      <div className="text-base font-bold tabular-nums text-[#edf5ff] mt-1">{value}</div>
    </div>
  );
}
