"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  AlertOctagon,
  BarChart3,
  Bot,
  Home,
  Layers,
  LogOut,
  Menu,
  Pause,
  Play,
  ShieldAlert,
  TrendingUp,
  User as UserIcon,
  Wallet,
  X,
} from "lucide-react";
import PwaInstallBanner from "@/components/PwaInstallBanner";
import { BRANDING, MarketKey, NAV_ITEMS } from "@/config/branding";
import { apiFetch, clearToken, getToken } from "@/lib/api";

interface AppShellProps {
  children: React.ReactNode;
  title?: string;
}

export default function AppShell({ children, title }: AppShellProps) {
  const pathname = usePathname();
  const router = useRouter();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [summary, setSummary] = useState<any>(null);
  const [confirmAction, setConfirmAction] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState(false);

  const loadSummary = async () => {
    try {
      const data: any = await apiFetch("/api/dashboard/summary");
      setSummary(data);
      if (data && data.market_selected === false && pathname !== "/select-market") {
        router.replace("/select-market");
      }
    } catch {
      // handled by apiFetch
    }
  };

  useEffect(() => {
    if (!getToken()) {
      router.push("/login");
      return;
    }
    loadSummary();
    const id = setInterval(loadSummary, 15000);
    return () => clearInterval(id);
  }, [router]);

  const triggerEmergency = async (action: string, confirm = false) => {
    setActionBusy(true);
    try {
      await apiFetch("/api/emergency", {
        method: "POST",
        body: JSON.stringify({ action, confirm, reason: `Triggered from terminal header: ${action}` }),
      });
      setConfirmAction(null);
      await loadSummary();
    } catch (err: any) {
      alert(err.message || "Action failed");
    } finally {
      setActionBusy(false);
    }
  };

  const activeMarket = ((summary?.active_market || "CRYPTO") as MarketKey);
  const visibleNavItems = NAV_ITEMS.filter((i) => !i.markets || i.markets.includes(activeMarket));
  const sections = Array.from(new Set(visibleNavItems.map((i) => i.section)));
  const brandName = summary?.project_name || BRANDING.appName;

  const handleMarketSwitch = async (nextMarket: MarketKey) => {
    if (nextMarket === activeMarket) return;
    if ((summary?.active_positions_count || 0) > 0) {
      const ok = window.confirm(
        `You have ${summary.active_positions_count} open paper position(s) in ${activeMarket}. Switching to ${nextMarket} keeps your existing positions safe and isolated. Continue?`
      );
      if (!ok) return;
    }
    setActionBusy(true);
    try {
      await apiFetch("/api/markets/select", {
        method: "POST",
        body: JSON.stringify({ market_type: nextMarket }),
      });
      if (typeof window !== "undefined") {
        localStorage.setItem("qt_active_market", nextMarket);
      }
      window.location.href = "/";
    } catch (err: any) {
      alert(err.message || "Failed to switch market");
      setActionBusy(false);
    }
  };
  const brandInitial = brandName.charAt(0).toUpperCase();

  return (
    <div className="min-h-screen text-[#edf5ff] flex">
      {/* Mobile Sidebar Backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 bg-black/70 backdrop-blur-sm z-40 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Neural Trade Glassmorphic Sidebar */}
      <aside
        className={`fixed lg:sticky top-0 left-0 z-50 h-screen w-[250px] bg-[#080f1bd6] backdrop-blur-xl border-r border-[#1b2b40] px-4 py-6 flex flex-col transition-transform duration-200 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        }`}
      >
        {/* Logo with orbiting ring */}
        <div className="flex items-center justify-between px-2 pb-6">
          <div className="flex items-center gap-3">
            <div className="relative w-9 h-9 rounded-[12px] grid place-items-center font-black text-lg text-[#07131c] bg-gradient-to-br from-[#5ef0c1] via-[#4b9eff] to-[#a58bff] shadow-[0_0_24px_rgba(78,185,255,0.28)]">
              {brandInitial}
              <span className="pointer-events-none absolute -inset-1 rounded-[15px] border border-[#69dfff55] animate-orbit-slow" />
            </div>
            <div>
              <div className="text-xs font-bold tracking-[1.6px] uppercase text-[#edf5ff]">{brandName}</div>
              <div className="text-[9px] tracking-[1.8px] text-[#7990ac] mt-0.5">INTELLIGENCE TERMINAL</div>
            </div>
          </div>
          <button className="lg:hidden text-[#8294ad] hover:text-white" onClick={() => setSidebarOpen(false)}>
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Grouped Navigation */}
        <nav className="flex-1 overflow-y-auto space-y-4 pr-1">
          {sections.map((sec) => (
            <div key={sec}>
              <div className="px-3 pb-1.5 text-[9px] font-semibold uppercase tracking-[1.8px] text-[#637994]">
                {sec}
              </div>
              <div className="space-y-1">
                {visibleNavItems.filter((i) => i.section === sec).map((item) => {
                  const active = pathname === item.href;
                  return (
                    <Link
                      key={item.href}
                      href={item.href}
                      onClick={() => setSidebarOpen(false)}
                      className={`relative flex items-center justify-between px-3 py-2 rounded-[10px] text-xs font-medium border transition-all duration-200 ${
                        active
                          ? "text-[#f2fbff] bg-gradient-to-r from-[#16344a] to-[#17243b] border-[#284d64] shadow-[inset_2px_0_#54f0bd,0_7px_25px_rgba(0,0,0,0.14)]"
                          : "text-[#91a3bb] border-transparent hover:text-[#eaf5ff] hover:bg-[#13243a] hover:translate-x-0.5"
                      }`}
                    >
                      <span>{item.label}</span>
                      {active && (
                        <span className="w-1.5 h-1.5 rounded-full bg-[#54f0bd] shadow-[0_0_10px_#54f0bd]" />
                      )}
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
        </nav>

        {/* Sidebar Foot Engine Card */}
        <div className="mt-4 space-y-2">
          <div className="rounded-[13px] border border-[#234458] bg-gradient-to-br from-[#102b32] to-[#101b2b] p-3">
            <div className="flex items-center text-[11px] font-semibold text-[#edf5ff]">
              <span
                className={`inline-block w-2 h-2 rounded-full mr-2 ${
                  summary?.bot_status === "RUNNING"
                    ? "bg-[#54f0bd] animate-nt-pulse"
                    : "bg-[#f8c66b]"
                }`}
              />
              {summary?.bot_status === "RUNNING"
                ? summary?.trading_mode === "LIVE"
                  ? "Live Spot engine active"
                  : "Simulation engine active"
                : `Engine ${summary?.bot_status || "PAUSED"}`}
            </div>
            <p className="text-[10px] text-[#829bb0] mt-1.5 leading-relaxed">
              {summary?.selected_wallet === "BINANCE"
                ? "Connected Binance Wallet · Spot-only guardrails"
                : "Demo environment · Virtual INR/USDT balance"}
            </p>
          </div>

          <button
            onClick={() => {
              clearToken();
              router.push("/login");
            }}
            className="w-full flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs text-[#8294ad] hover:text-[#ff718e] hover:bg-[#13243a]"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Sticky Glass Topbar */}
        <header className="min-h-[68px] sticky top-0 z-30 bg-[#0a1322b8] backdrop-blur-xl border-b border-[#1b2b40] px-4 md:px-8 py-2.5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              className="lg:hidden p-1.5 rounded-lg border border-[#2a405c] bg-[#14243a] text-[#cfe0f4]"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="text-xs text-[#7186a1]">
              Terminal &nbsp;/&nbsp; <b className="text-[#e8f2ff] font-semibold">{title || "Overview"}</b>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Persistent Global Market Switcher */}
            <div className="flex items-center rounded-full border border-[#29415b] bg-[#0b1624] p-0.5 text-[10px]">
              {(
                [
                  { key: "INDIAN", label: "Indian Market" },
                  { key: "FOREX", label: "Forex Market" },
                  { key: "CRYPTO", label: "Crypto Market" },
                ] as { key: MarketKey; label: string }[]
              ).map((m) => (
                <button
                  key={m.key}
                  type="button"
                  disabled={actionBusy}
                  onClick={() => handleMarketSwitch(m.key)}
                  className={`px-2.5 py-1 rounded-full font-semibold transition-all ${
                    activeMarket === m.key
                      ? "bg-[#16344a] text-[#5ef0c1] border border-[#2e698a]"
                      : "text-[#8294ad] hover:text-white"
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>

            {/* Switch Account: Demo vs Real Binance (Crypto only) or Paper Mode badge */}
            {activeMarket === "CRYPTO" ? (
              <div className="flex items-center rounded-full border border-[#29415b] bg-[#101e30] p-0.5 text-[10px]">
                <button
                  type="button"
                  disabled={actionBusy}
                  onClick={async () => {
                    setActionBusy(true);
                    try {
                      await apiFetch("/api/account/switch?account_type=DEMO", { method: "POST" });
                      window.location.reload();
                    } catch (err: any) {
                      alert(err.message || "Failed to switch to Demo Account");
                    } finally {
                      setActionBusy(false);
                    }
                  }}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-semibold transition-all ${
                    summary?.selected_wallet !== "BINANCE"
                      ? "bg-[#332713] text-[#f8c66b] border border-[#755b30]"
                      : "text-[#8294ad] hover:text-white"
                  }`}
                >
                  <Wallet className="w-3 h-3" />
                  Demo Account
                </button>
                <button
                  type="button"
                  disabled={actionBusy}
                  onClick={async () => {
                    setActionBusy(true);
                    try {
                      await apiFetch("/api/account/switch?account_type=BINANCE", { method: "POST" });
                      window.location.reload();
                    } catch (err: any) {
                      alert(err.message || "Failed to switch to Real Binance");
                      router.push("/binance");
                    } finally {
                      setActionBusy(false);
                    }
                  }}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-semibold transition-all ${
                    summary?.selected_wallet === "BINANCE"
                      ? "bg-[#123b34] text-[#54f0bd] border border-[#267c63]"
                      : "text-[#8294ad] hover:text-white"
                  }`}
                >
                  <TrendingUp className="w-3 h-3" />
                  Real Binance
                </button>
              </div>
            ) : (
              <div className="px-2.5 py-1 rounded-full border border-[#3a4f6b] bg-[#101e30] text-[10px] font-semibold text-[#f8c66b]">
                {activeMarket === "INDIAN" ? "PAPER TRADING (INR)" : "PAPER TRADING (USD)"}
              </div>
            )}

            {/* Engine Controls */}
            {summary?.bot_status !== "RUNNING" ? (
              <button
                disabled={actionBusy}
                onClick={() => triggerEmergency("RESUME_BOT", false)}
                className="px-3 py-1.5 rounded-[9px] text-[11px] font-semibold bg-gradient-to-r from-[#1e9d87] to-[#287fc5] text-white shadow-[0_6px_20px_rgba(28,156,135,0.35)] flex items-center gap-1"
              >
                <Play className="w-3 h-3" /> Resume Engine
              </button>
            ) : (
              <button
                disabled={actionBusy}
                onClick={() => triggerEmergency("PAUSE_BOT", false)}
                className="px-3 py-1.5 rounded-[9px] text-[11px] font-medium border border-[#2a405c] bg-[#14243a] text-[#cfe0f4] hover:border-[#5c88ae] flex items-center gap-1"
              >
                <Pause className="w-3 h-3" /> Pause Engine
              </button>
            )}

            <button
              disabled={actionBusy}
              onClick={() => setConfirmAction("EMERGENCY_STOP_ALL")}
              className="px-3 py-1.5 rounded-[9px] text-[11px] font-semibold border border-[#703447] bg-[#351b2a] text-[#ff9aac] hover:border-[#ff718e] flex items-center gap-1"
            >
              <AlertOctagon className="w-3 h-3" /> Emergency Stop
            </button>
          </div>
        </header>

        <main className="flex-1 max-w-[1640px] w-full mx-auto px-3 sm:px-6 md:px-8 py-4 sm:py-6 pb-24 lg:pb-10 overflow-x-hidden">
          <PwaInstallBanner />
          {children}
        </main>

        {/* Sticky Mobile Bottom Nav (Safe-Area Aware) */}
        <nav className="lg:hidden fixed bottom-0 inset-x-0 z-40 bg-[#080f1bf5] backdrop-blur-xl border-t border-[#1b2b40] px-1.5 pt-1.5 pb-[calc(0.375rem+env(safe-area-inset-bottom))] flex items-center justify-around">
          {[
            { label: "Home", href: "/", icon: Home },
            { label: "Markets", href: "/market", icon: TrendingUp },
            { label: "AI Signals", href: "/ai-monitor", icon: Bot },
            { label: "Open Trades", href: "/positions", icon: Layers },
            { label: "Profile", href: "/profile", icon: UserIcon },
          ].map((tab) => {
            const Icon = tab.icon;
            const active = pathname === tab.href;
            return (
              <Link
                key={tab.href}
                href={tab.href}
                className={`flex flex-col items-center justify-center min-w-[54px] py-1 px-1 rounded-lg text-[10px] font-medium transition-colors ${
                  active ? "text-[#54f0bd]" : "text-[#8294ad] hover:text-white"
                }`}
              >
                <Icon className="w-4 h-4 mb-0.5" />
                <span className="truncate max-w-[64px]">{tab.label}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      {/* Confirmation Modal */}
      {confirmAction && (
        <div className="fixed inset-0 bg-black/75 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="nt-card max-w-md w-full p-5 space-y-4 border-[#703447]">
            <div className="flex items-center gap-2 text-[#ff718e] font-semibold text-sm">
              <ShieldAlert className="w-5 h-5" />
              Confirm Emergency Action
            </div>
            <p className="text-xs text-[#a8bad0] leading-relaxed">
              Executing <span className="font-semibold text-white">{confirmAction}</span> will immediately halt all new entries and pause the engine while preserving protective stop-loss orders on open positions.
            </p>
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setConfirmAction(null)}
                className="px-3 py-1.5 rounded-lg text-xs border border-[#2a405c] bg-[#14243a] text-[#cfe0f4]"
              >
                Cancel
              </button>
              <button
                disabled={actionBusy}
                onClick={() => triggerEmergency(confirmAction, true)}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#ff718e] text-[#080d18]"
              >
                Confirm & Execute
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
