"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function NotificationsPage() {
  const [items, setItems] = useState<any[]>([]);

  const load = () => {
    apiFetch("/api/notifications").then(setItems).catch(() => {});
  };

  useEffect(() => {
    load();
  }, []);

  const markAllRead = async () => {
    await apiFetch("/api/notifications/read-all", { method: "POST" });
    load();
  };

  return (
    <AppShell title="Notifications & Alerts">
      <div className="space-y-4 max-w-4xl">
        <div className="flex justify-end">
          <button onClick={markAllRead} className="px-3 py-1.5 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200">
            Mark All as Read
          </button>
        </div>

        <div className="space-y-2">
          {items.length === 0 && (
            <div className="p-6 text-center text-xs text-slate-500 bg-[#0d131d] border border-slate-800 rounded-lg">
              No notifications yet.
            </div>
          )}
          {items.map((n) => (
            <div
              key={n.id}
              className={`p-3 rounded-lg border text-xs ${
                n.severity === "CRITICAL"
                  ? "bg-rose-950/30 border-rose-800"
                  : n.severity === "WARNING"
                  ? "bg-amber-950/20 border-amber-800/70"
                  : "bg-[#0d131d] border-slate-800"
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-100">{n.title}</span>
                <span className="text-[10px] text-slate-400">
                  {n.channel} • {new Date(n.created_at).toLocaleString()}
                </span>
              </div>
              <p className="text-slate-300 mt-1">{n.message}</p>
            </div>
          ))}
        </div>
      </div>
    </AppShell>
  );
}
