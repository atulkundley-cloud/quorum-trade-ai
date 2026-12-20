"use client";

import React, { useState } from "react";
import Link from "next/link";
import { BRANDING } from "@/config/branding";
import { apiFetch } from "@/lib/api";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [step, setStep] = useState<"request" | "reset">("request");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const requestReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    try {
      const res = await apiFetch("/api/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      setMsg(res.message + (res.dev_reset_token ? ` (Token: ${res.dev_reset_token})` : ""));
      setStep("reset");
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const confirmReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    try {
      const res = await apiFetch("/api/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ email, token, new_password: newPassword }),
      });
      setMsg(res.message);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <div className="nt-card max-w-md w-full p-6 space-y-4">
        <h1 className="text-lg font-bold text-[#edf5ff]">{BRANDING.appName} — Reset Password</h1>
        {msg && <div className="p-2.5 rounded bg-[#123b34] border border-[#267c63] text-xs text-[#54f0bd]">{msg}</div>}
        {err && <div className="p-2.5 rounded bg-[#351b2a] border border-[#703447] text-xs text-[#ff9aac]">{err}</div>}

        {step === "request" ? (
          <form onSubmit={requestReset} className="space-y-3 text-xs">
            <input
              type="email"
              required
              placeholder="Account email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-3 py-2 rounded bg-[#080d18] border border-[#2a3d55] text-[#edf5ff]"
            />
            <button type="submit" className="w-full py-2 rounded bg-gradient-to-r from-[#1e9d87] to-[#287fc5] font-semibold text-white">
              Request Reset Token
            </button>
          </form>
        ) : (
          <form onSubmit={confirmReset} className="space-y-3 text-xs">
            <input
              type="text"
              required
              placeholder="Reset token"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="w-full px-3 py-2 rounded bg-[#080d18] border border-[#2a3d55] text-[#edf5ff]"
            />
            <input
              type="password"
              required
              minLength={8}
              placeholder="New password (min 8 chars)"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full px-3 py-2 rounded bg-[#080d18] border border-[#2a3d55] text-[#edf5ff]"
            />
            <button type="submit" className="w-full py-2 rounded bg-gradient-to-r from-[#1e9d87] to-[#287fc5] font-semibold text-white">
              Update Password
            </button>
          </form>
        )}

        <div className="text-xs text-center text-[#8294ad]">
          <Link href="/login" className="text-[#54f0bd] hover:underline">
            Back to Sign In
          </Link>
        </div>
      </div>
    </div>
  );
}
