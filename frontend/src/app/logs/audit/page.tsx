"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function AuditLogsPage() {
  const [logs, setLogs] = useState<any[]>([]);

  useEffect(() => {
    apiFetch("/api/logs/audit").then(setLogs).catch(() => {});
  }, []);

  return (
    <AppShell title="Security & Action Audit Logs">
      <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 overflow-x-auto">
        <table className="w-full text-xs text-left">
          <thead className="text-slate-400 border-b border-slate-800">
            <tr>
              <th className="py-2 pr-3">Timestamp</th>
              <th className="py-2 pr-3">Action</th>
              <th className="py-2 pr-3">Resource</th>
              <th className="py-2 pr-3">IP Address</th>
              <th className="py-2">Details</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-800/60">
            {logs.map((l) => (
              <tr key={l.id}>
                <td className="py-2 pr-3 text-slate-400 whitespace-nowrap">{new Date(l.created_at).toLocaleString()}</td>
                <td className="py-2 pr-3 font-semibold text-slate-100">{l.action}</td>
                <td className="py-2 pr-3 text-slate-300">{l.resource_type} ({l.resource_id || "-"})</td>
                <td className="py-2 pr-3 text-slate-400">{l.ip_address || "-"}</td>
                <td className="py-2 text-slate-400 font-mono text-[11px]">{JSON.stringify(l.details_json)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </AppShell>
  );
}
