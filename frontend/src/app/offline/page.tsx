"use client";

import React from "react";
import { RefreshCw, WifiOff } from "lucide-react";

export default function OfflinePage() {
  return (
    <div className="min-h-screen bg-[#080d18] text-[#edf5ff] flex items-center justify-center p-6">
      <div className="nt-card max-w-md w-full p-6 text-center space-y-4">
        <div className="w-12 h-12 rounded-2xl bg-[#123b34]/60 border border-[#267c63] grid place-items-center mx-auto text-[#54f0bd]">
          <WifiOff className="w-6 h-6" />
        </div>
        <h1 className="text-lg font-bold">You are offline</h1>
        <p className="text-xs text-[#8294ad] leading-relaxed">
          Live market prices, AI consensus, and order execution require an active internet connection so stale prices are never shown as live.
        </p>
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-[#1e9d87] to-[#287fc5] text-xs font-semibold text-white"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Reconnect Now
        </button>
      </div>
    </div>
  );
}
