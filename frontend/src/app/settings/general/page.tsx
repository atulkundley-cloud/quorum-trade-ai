"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function GeneralSettingsPage() {
  const [projectName, setProjectName] = useState("QuorumTrade AI");
  const [msg, setMsg] = useState("");

  useEffect(() => {
    apiFetch("/api/settings/trading")
      .then((s) => {
        if (s?.project_name) setProjectName(s.project_name);
      })
      .catch(() => {});
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    await apiFetch("/api/settings/trading", {
      method: "PUT",
      body: JSON.stringify({ project_name: projectName }),
    });
    setMsg("General branding settings saved.");
  };

  return (
    <AppShell title="General & Branding Settings">
      <form onSubmit={save} className="bg-[#0d131d] border border-slate-800 rounded-lg p-5 max-w-xl space-y-4 text-xs">
        {msg && <div className="p-2.5 rounded bg-emerald-950/50 border border-emerald-800 text-emerald-300">{msg}</div>}
        <div>
          <label className="block text-slate-400 mb-1">Configurable Project Name</label>
          <input
            type="text"
            value={projectName}
            onChange={(e) => setProjectName(e.target.value)}
            className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
          />
          <p className="text-[10px] text-slate-500 mt-1">
            Also configurable globally via NEXT_PUBLIC_APP_NAME and APP_NAME environment variables.
          </p>
        </div>
        <button type="submit" className="px-4 py-2 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-semibold">
          Save Branding
        </button>
      </form>
    </AppShell>
  );
}
