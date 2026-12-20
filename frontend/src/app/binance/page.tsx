"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch, formatNum } from "@/lib/api";

export default function BinanceConnectionPage() {
  const [connections, setConnections] = useState<any[]>([]);
  const [balances, setBalances] = useState<any[]>([]);
  const [env, setEnv] = useState<"testnet" | "live">("testnet");
  const [apiKey, setApiKey] = useState("");
  const [apiSecret, setApiSecret] = useState("");
  const [ipRestricted, setIpRestricted] = useState(false);
  const [msg, setMsg] = useState("");

  const load = async () => {
    const conns = await apiFetch<any[]>("/api/binance/connections");
    setConnections(conns);
    const bal = await apiFetch(`/api/binance/balances?environment=${env}`);
    setBalances(bal.balances || []);
  };

  useEffect(() => {
    load().catch(() => {});
  }, [env]);

  const saveConnection = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    try {
      await apiFetch("/api/binance/connections", {
        method: "POST",
        body: JSON.stringify({
          environment: env,
          api_key: apiKey,
          api_secret: apiSecret,
          ip_restricted: ipRestricted,
        }),
      });
      setApiKey("");
      setApiSecret("");
      setMsg(`Saved Binance ${env} Spot connection.`);
      await load();
    } catch (err: any) {
      setMsg(`Error: ${err.message}`);
    }
  };

  const testConn = async (environment: string) => {
    setMsg(`Testing ${environment}...`);
    const res = await apiFetch(`/api/binance/connections/${environment}/test`, { method: "POST" });
    setMsg(res.ok ? `Binance ${environment} Spot verified (withdrawals disabled).` : `Failed: ${res.error}`);
    await load();
  };

  return (
    <AppShell title="Binance Spot Connection">
      <div className="space-y-5">
        <div className="p-3 rounded bg-amber-950/30 border border-amber-800/60 text-xs text-amber-200">
          Spot Trading Only: Never enable Futures, Margin, or Withdrawal permissions on your Binance API key.
        </div>

        {msg && <div className="p-3 rounded bg-[#0d131d] border border-slate-700 text-xs text-slate-200">{msg}</div>}

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <form onSubmit={saveConnection} className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-3">
            <h2 className="text-sm font-semibold text-slate-100">Configure API Credentials</h2>
            <div className="flex gap-2">
              {(["testnet", "live"] as const).map((item) => (
                <button
                  type="button"
                  key={item}
                  onClick={() => setEnv(item)}
                  className={`px-3 py-1 rounded text-xs font-medium uppercase ${
                    env === item ? "bg-emerald-700 text-white" : "bg-[#090d14] text-slate-400 border border-slate-700"
                  }`}
                >
                  {item}
                </button>
              ))}
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">API Key</label>
              <input
                type="password"
                required
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                className="w-full px-3 py-1.5 rounded bg-[#090d14] border border-slate-700 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">API Secret</label>
              <input
                type="password"
                required
                value={apiSecret}
                onChange={(e) => setApiSecret(e.target.value)}
                className="w-full px-3 py-1.5 rounded bg-[#090d14] border border-slate-700 text-xs text-slate-100"
              />
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={ipRestricted}
                onChange={(e) => setIpRestricted(e.target.checked)}
              />
              IP Access Restriction Enabled on Binance
            </label>
            <button type="submit" className="px-4 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white">
              Verify & Save Encrypted Key
            </button>
          </form>

          <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-3">
            <h2 className="text-sm font-semibold text-slate-100">Configured Connections</h2>
            {connections.length === 0 && <p className="text-xs text-slate-500">No Binance connections configured.</p>}
            {connections.map((c) => (
              <div key={c.id} className="p-3 rounded bg-[#090d14] border border-slate-800 flex items-center justify-between">
                <div className="space-y-1 text-xs">
                  <div className="font-semibold uppercase text-slate-100">
                    {c.environment} ({c.key_mask})
                  </div>
                  <div className="text-slate-400">
                    Status: {c.status} • Withdrawals Disabled:{" "}
                    {c.withdrawal_disabled_verified ? "Verified" : "Unverified"}
                  </div>
                  {c.last_error && <div className="text-rose-400">{c.last_error}</div>}
                </div>
                <button
                  onClick={() => testConn(c.environment)}
                  className="px-3 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200"
                >
                  Test
                </button>
              </div>
            ))}
          </div>
        </div>

        {/* Spot Balances */}
        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">
            Binance Spot Balances ({env.toUpperCase()})
          </h2>
          {balances.length === 0 ? (
            <p className="text-xs text-slate-500">Connect a valid {env} Spot key to view balances.</p>
          ) : (
            <table className="w-full text-xs text-left tabular-nums">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2">Asset</th>
                  <th className="py-2">Free</th>
                  <th className="py-2">Locked</th>
                  <th className="py-2">Total</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/60">
                {balances.map((b) => (
                  <tr key={b.asset}>
                    <td className="py-2 font-semibold text-slate-100">{b.asset}</td>
                    <td className="py-2">{formatNum(b.free, 6)}</td>
                    <td className="py-2">{formatNum(b.locked, 6)}</td>
                    <td className="py-2">{formatNum(b.total, 6)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </AppShell>
  );
}
