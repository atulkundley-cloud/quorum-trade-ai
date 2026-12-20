"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function SystemLogsPage() {
  const [logs, setLogs] = useState<any[]>([]);

  useEffect(() => {
    apiFetch("/api/logs/system").then(setLogs).catch(() => {});
  }, []);

  return (
    <AppShell title="System Logs">
      <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 overflow-x-auto">
        <table className="w-full text-xs text-left">
          <thead className="text-slate-400 border-b border-slate-800">
            <tr>
              <th className="py-2 pr-3">Timestamp</th>
              <th className="py-2 pr-3">Level</th>
              <th className="py-2 pr-3">Component</th>
              <th className="py-2">Message</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {logs.map((l) => (
              <tr key={l.id}>
                <td className="py-2 pr-3 text-slate-400 whitespace-nowrap">{new Date(l.created_at).toLocaleString()}</td>
                <td className={`py-2 pr-3 font-semibold ${l.level === "ERROR" ? "text-rose-400" : l.level === "WARNING" ? "text-amber-400" : "text-emerald-400"}`}>
                  {l.level}
                </td>
                <td className="py-2 pr-3 text-slate-300">{l.component}</td>
                <td className="py-2 text-slate-200">{l.message}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </AppShell>
  );
}
