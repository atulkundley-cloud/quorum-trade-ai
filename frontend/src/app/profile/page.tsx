"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function ProfilePage() {
  const [user, setUser] = useState<any>(null);

  useEffect(() => {
    apiFetch("/api/auth/me").then(setUser).catch(() => {});
  }, []);

  return (
    <AppShell title="User Profile">
      <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-5 max-w-xl space-y-3 text-xs">
        <div><span className="text-slate-400 block">Username</span><span className="text-sm font-semibold text-slate-100">{user?.username || "-"}</span></div>
        <div><span className="text-slate-400 block">Email</span><span className="text-slate-200">{user?.email || "-"}</span></div>
        <div><span className="text-slate-400 block">Full Name</span><span className="text-slate-200">{user?.full_name || "-"}</span></div>
        <div><span className="text-slate-400 block">Role</span><span className="text-slate-200">{user?.is_admin ? "Administrator" : "Trader"}</span></div>
      </div>
    </AppShell>
  );
}
