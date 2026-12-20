"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch, formatNum } from "@/lib/api";

export default function AIConfigPage() {
  const [providers, setProviders] = useState<any[]>([]);
  const [forms, setForms] = useState<Record<string, any>>({});
  const [customInstr, setCustomInstr] = useState("");
  const [savingInstr, setSavingInstr] = useState(false);
  const [msg, setMsg] = useState("");

  const load = async () => {
    const [data, tradingSet] = await Promise.all([
      apiFetch<any[]>("/api/ai/providers"),
      apiFetch<any>("/api/settings/trading").catch(() => null),
    ]);
    setProviders(data);
    if (tradingSet && typeof tradingSet.custom_ai_instructions === "string") {
      setCustomInstr(tradingSet.custom_ai_instructions);
    }
    const nextForms: Record<string, any> = {};
    for (const p of data) {
      nextForms[p.provider_key] = {
        enabled: p.enabled,
        api_key: "",
        model_name: p.model_name,
        timeout_seconds: p.timeout_seconds,
        max_retries: p.max_retries,
      };
    }
    setForms(nextForms);
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const saveProvider = async (key: string) => {
    setMsg("");
    try {
      const payload = { ...forms[key] };
      if (!payload.api_key) delete payload.api_key;
      await apiFetch(`/api/ai/providers/${key}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      setMsg(`Saved ${key} configuration.`);
      await load();
    } catch (err: any) {
      setMsg(`Error saving ${key}: ${err.message}`);
    }
  };

  const testProvider = async (key: string) => {
    setMsg(`Testing ${key}...`);
    try {
      const res = await apiFetch(`/api/ai/providers/${key}/test`, { method: "POST" });
      setMsg(res.ok ? `${key} connected (${res.latency_ms} ms)` : `${key} failed: ${res.error}`);
      await load();
    } catch (err: any) {
      setMsg(`${key} test failed: ${err.message}`);
    }
  };

  const saveInstructions = async () => {
    setSavingInstr(true);
    setMsg("");
    try {
      await apiFetch("/api/settings/trading", {
        method: "PUT",
        body: JSON.stringify({ custom_ai_instructions: customInstr }),
      });
      setMsg("Saved shared AI instructions! All enabled AIs will follow them simultaneously.");
    } catch (err: any) {
      setMsg(`Error saving instructions: ${err.message}`);
    } finally {
      setSavingInstr(false);
    }
  };

  return (
    <AppShell title="AI Provider Configuration">
      <div className="space-y-4">
        <div className="nt-card p-3.5 text-xs text-[#8294ad] space-y-1">
          <div className="font-semibold text-[#54f0bd]">Supported Official Free-Tier &amp; Paid API Keys (Encrypted at Rest)</div>
          <p>
            Only anonymized market candles &amp; technical indicators are sent to AIs — never your Binance keys or personal data.
            Auto-routed free keys: <strong className="text-[#edf5ff]">Gemini</strong> (AIza...),{" "}
            <strong className="text-[#edf5ff]">Groq</strong> (gsk_...),{" "}
            <strong className="text-[#edf5ff]">Cerebras</strong> (csk-...),{" "}
            <strong className="text-[#edf5ff]">GitHub Models</strong> (github_pat_...),{" "}
            <strong className="text-[#edf5ff]">NVIDIA NIM</strong> (nvapi-...),{" "}
            <strong className="text-[#edf5ff]">OpenRouter</strong> (sk-or-...).
          </p>
        </div>

        {/* Shared Custom Instructions for All Enabled AIs */}
        <div className="nt-card p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-[#edf5ff]">Shared Instructions for All Enabled AIs</h2>
              <p className="text-[11px] text-[#8294ad]">
                Jo bhi AIs enabled hain, sabko ye same instructions ek saath milengi. Strategy &amp; Risk limits (stop-loss, max loss) hamesha active rahenge.
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5 text-[10px]">
              <button
                type="button"
                onClick={() =>
                  setCustomInstr(
                    "Focus on high-probability 1m/5m scalping setups. Only enter BUY when EMA 9 > EMA 21, RSI is between 48-68, and volume is above 20-period average. Target quick 0.5%-1.0% moves with tight ATR stop-loss."
                  )
                }
                className="px-2 py-1 rounded border border-[#29415b] bg-[#101e30] text-[#cfe0f4] hover:border-[#54f0bd]"
              >
                Scalping Preset
              </button>
              <button
                type="button"
                onClick={() =>
                  setCustomInstr(
                    "Be conservative. Avoid sideways/choppy markets. Only recommend BUY when 1m, 5m, and 15m trends all align bullishly with strong volume breakout and minimum 2.0 R:R."
                  )
                }
                className="px-2 py-1 rounded border border-[#29415b] bg-[#101e30] text-[#cfe0f4] hover:border-[#54f0bd]"
              >
                Conservative Trend Preset
              </button>
              <button
                type="button"
                onClick={() => setCustomInstr("")}
                className="px-2 py-1 rounded border border-[#29415b] bg-[#101e30] text-[#8294ad] hover:text-white"
              >
                Clear
              </button>
            </div>
          </div>
          <textarea
            rows={3}
            maxLength={2000}
            value={customInstr}
            onChange={(e) => setCustomInstr(e.target.value)}
            placeholder="Example: Focus on 1m scalping with volume confirmation. Avoid trading during low volume or flat RSI (45-55). Prefer tight stop-loss below recent swing low..."
            className="w-full px-3 py-2 rounded-lg bg-[#080d18] border border-[#29415b] text-xs text-[#edf5ff] placeholder:text-[#5c728f] focus:outline-none focus:border-[#54f0bd]"
          />
          <div className="flex items-center justify-between">
            <span className="text-[10px] text-[#8294ad]">{customInstr.length} / 2000 chars</span>
            <button
              type="button"
              disabled={savingInstr}
              onClick={saveInstructions}
              className="px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-[#1e9d87] to-[#287fc5] text-xs font-semibold text-white disabled:opacity-50"
            >
              {savingInstr ? "Saving..." : "Save Instructions to All Enabled AIs"}
            </button>
          </div>
        </div>
        {msg && (
          <div className="p-3 rounded bg-[#0d131d] border border-slate-700 text-xs text-slate-200">{msg}</div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {providers.map((p) => {
            const f = forms[p.provider_key] || {};
            return (
              <div key={p.provider_key} className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-3">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-100">{p.display_name}</h2>
                    <div className="text-[11px] text-slate-400">
                      Status: <span className="text-slate-200">{p.status}</span> • Key:{" "}
                      {p.has_api_key ? p.key_mask : "Not set"}
                    </div>
                  </div>
                  <label className="flex items-center gap-1.5 text-xs text-slate-300">
                    <input
                      type="checkbox"
                      checked={Boolean(f.enabled)}
                      onChange={(e) =>
                        setForms({ ...forms, [p.provider_key]: { ...f, enabled: e.target.checked } })
                      }
                    />
                    Enabled
                  </label>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div>
                    <label className="block text-slate-400 mb-1">API Key (stored encrypted)</label>
                    <input
                      type="password"
                      placeholder={p.has_api_key ? "Enter new key to replace" : "Paste API key"}
                      value={f.api_key || ""}
                      onChange={(e) =>
                        setForms({ ...forms, [p.provider_key]: { ...f, api_key: e.target.value } })
                      }
                      className="w-full px-2.5 py-1.5 rounded bg-[#090d14] border border-slate-700 text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Model Name</label>
                    <input
                      type="text"
                      value={f.model_name || ""}
                      onChange={(e) =>
                        setForms({ ...forms, [p.provider_key]: { ...f, model_name: e.target.value } })
                      }
                      className="w-full px-2.5 py-1.5 rounded bg-[#090d14] border border-slate-700 text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Timeout (seconds)</label>
                    <input
                      type="number"
                      value={f.timeout_seconds ?? 15}
                      onChange={(e) =>
                        setForms({
                          ...forms,
                          [p.provider_key]: { ...f, timeout_seconds: Number(e.target.value) },
                        })
                      }
                      className="w-full px-2.5 py-1.5 rounded bg-[#090d14] border border-slate-700 text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="block text-slate-400 mb-1">Max Retries</label>
                    <input
                      type="number"
                      value={f.max_retries ?? 1}
                      onChange={(e) =>
                        setForms({
                          ...forms,
                          [p.provider_key]: { ...f, max_retries: Number(e.target.value) },
                        })
                      }
                      className="w-full px-2.5 py-1.5 rounded bg-[#090d14] border border-slate-700 text-slate-100"
                    />
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-slate-400">
                  <div>
                    Calls: {p.total_calls} • Errors: {p.total_errors} • Latency:{" "}
                    {p.last_latency_ms ? `${formatNum(p.last_latency_ms, 0)} ms` : "-"}
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => testProvider(p.provider_key)}
                      className="px-3 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs"
                    >
                      Test Connection
                    </button>
                    <button
                      onClick={() => saveProvider(p.provider_key)}
                      className="px-3 py-1 rounded bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium"
                    >
                      Save
                    </button>
                  </div>
                </div>
                {p.last_error && <div className="text-[11px] text-rose-400">Last error: {p.last_error}</div>}
              </div>
            );
          })}
        </div>
      </div>
    </AppShell>
  );
}
