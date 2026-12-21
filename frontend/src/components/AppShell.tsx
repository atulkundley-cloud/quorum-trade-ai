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
    <div className="min-h-screen text-slate-900 flex">
      {/* Mobile Sidebar Backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 bg-slate-900/35 backdrop-blur-sm z-40 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Clean Light Fintech Sidebar */}
      <aside
        className={`fixed lg:sticky top-0 left-0 z-50 h-screen w-[250px] bg-white/95 backdrop-blur-xl border-r border-slate-200 px-4 py-6 flex flex-col transition-transform duration-200 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        }`}
      >
        {/* Logo */}
        <div className="flex items-center justify-between px-2 pb-6">
          <div className="flex items-center gap-3">
            <div className="relative w-9 h-9 rounded-[12px] grid place-items-center font-black text-lg text-white bg-gradient-to-br from-emerald-500 via-sky-500 to-indigo-500 shadow-md shadow-sky-500/20">
              {brandInitial}
            </div>
            <div>
              <div className="text-xs font-bold tracking-[1.4px] uppercase text-slate-900">{brandName}</div>
              <div className="text-[9px] tracking-[1.6px] text-slate-500 mt-0.5">INTELLIGENCE TERMINAL</div>
            </div>
          </div>
          <button className="lg:hidden text-slate-500 hover:text-slate-900" onClick={() => setSidebarOpen(false)}>
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Grouped Navigation */}
        <nav className="flex-1 overflow-y-auto space-y-4 pr-1">
          {sections.map((sec) => (
            <div key={sec}>
              <div className="px-3 pb-1.5 text-[9px] font-semibold uppercase tracking-[1.8px] text-slate-400">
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
                      className={`relative flex items-center justify-between px-3 py-2 rounded-[10px] text-xs font-medium border transition-all duration-150 ${
                        active
                          ? "text-sky-700 bg-sky-50 border-sky-200 font-semibold shadow-sm"
                          : "text-slate-600 border-transparent hover:text-slate-900 hover:bg-slate-100"
                      }`}
                    >
                      <span>{item.label}</span>
                      {active && (
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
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
          <div className="rounded-[13px] border border-emerald-200 bg-emerald-50/70 p-3">
            <div className="flex items-center text-[11px] font-semibold text-slate-800">
              <span
                className={`inline-block w-2 h-2 rounded-full mr-2 ${
                  summary?.bot_status === "RUNNING"
                    ? "bg-emerald-500 animate-pulse"
                    : "bg-amber-500"
                }`}
              />
              {summary?.bot_status === "RUNNING"
                ? summary?.trading_mode === "LIVE"
                  ? "Live Spot engine active"
                  : "Simulation engine active"
                : `Engine ${summary?.bot_status || "PAUSED"}`}
            </div>
            <p className="text-[10px] text-slate-600 mt-1.5 leading-relaxed">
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
            className="w-full flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs text-slate-500 hover:text-rose-600 hover:bg-rose-50"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Sticky Clean Topbar */}
        <header className="sticky top-0 z-30 bg-white/95 backdrop-blur-xl border-b border-slate-200 px-3 sm:px-6 md:px-8 py-2 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <button
              className="lg:hidden p-1.5 rounded-lg border border-slate-300 bg-white text-slate-700"
              onClick={() => setSidebarOpen(true)}
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="text-xs text-slate-500 truncate">
              Terminal &nbsp;/&nbsp; <b className="text-slate-900 font-semibold">{title || "Overview"}</b>
            </div>
          </div>

          <div className="flex flex-nowrap overflow-x-auto items-center gap-1.5 pb-0.5 sm:pb-0">
            {/* Persistent Global Market Switcher */}
            <div className="shrink-0 flex items-center rounded-full border border-slate-200 bg-slate-100 p-0.5 text-[10px]">
              {(
                [
                  { key: "INDIAN", label: "Indian" },
                  { key: "FOREX", label: "Forex" },
                  { key: "CRYPTO", label: "Crypto" },
                ] as { key: MarketKey; label: string }[]
              ).map((m) => (
                <button
                  key={m.key}
                  type="button"
                  disabled={actionBusy}
                  onClick={() => handleMarketSwitch(m.key)}
                  className={`px-2.5 py-1 rounded-full font-semibold transition-all whitespace-nowrap ${
                    activeMarket === m.key
                      ? "bg-white text-sky-700 border border-sky-200 shadow-sm"
                      : "text-slate-600 hover:text-slate-900"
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
              <div className="shrink-0 whitespace-nowrap px-2.5 py-1 rounded-full border border-amber-300 bg-amber-50 text-[10px] font-semibold text-amber-800">
                {activeMarket === "INDIAN" ? "DEMO (INR)" : "DEMO (USD)"}
              </div>
            )}

            {/* Engine Controls */}
            {summary?.bot_status !== "RUNNING" ? (
              <button
                disabled={actionBusy}
                onClick={() => triggerEmergency("RESUME_BOT", false)}
                className="shrink-0 whitespace-nowrap px-2.5 py-1 rounded-[9px] text-[10px] font-semibold bg-emerald-600 hover:bg-emerald-500 text-white shadow-sm flex items-center gap-1"
              >
                <Play className="w-3 h-3" /> Resume
              </button>
            ) : (
              <button
                disabled={actionBusy}
                onClick={() => triggerEmergency("PAUSE_BOT", false)}
                className="shrink-0 whitespace-nowrap px-2.5 py-1 rounded-[9px] text-[10px] font-medium border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 flex items-center gap-1"
              >
                <Pause className="w-3 h-3" /> Pause
              </button>
            )}

            <button
              disabled={actionBusy}
              onClick={() => setConfirmAction("EMERGENCY_STOP_ALL")}
              className="shrink-0 whitespace-nowrap px-2.5 py-1 rounded-[9px] text-[10px] font-semibold border border-rose-300 bg-rose-50 text-rose-700 hover:bg-rose-100 flex items-center gap-1"
            >
              <AlertOctagon className="w-3 h-3" /> Stop
            </button>
          </div>
        </header>

        <main className="flex-1 max-w-[1640px] w-full mx-auto px-3 sm:px-6 md:px-8 py-4 sm:py-6 pb-24 lg:pb-10 overflow-x-hidden">
          <PwaInstallBanner />
          {children}
        </main>

        {/* Sticky Mobile Bottom Nav (Safe-Area Aware) */}
        <nav className="lg:hidden fixed bottom-0 inset-x-0 z-40 bg-white/95 backdrop-blur-xl border-t border-slate-200 px-1.5 pt-1.5 pb-[calc(0.375rem+env(safe-area-inset-bottom))] flex items-center justify-around">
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
                  active ? "text-sky-600 font-semibold" : "text-slate-500 hover:text-slate-900"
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
        <div className="fixed inset-0 bg-slate-900/40 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="nt-card max-w-md w-full p-5 space-y-4 border-rose-200">
            <div className="flex items-center gap-2 text-rose-600 font-semibold text-sm">
              <ShieldAlert className="w-5 h-5" />
              Confirm Emergency Action
            </div>
            <p className="text-xs text-slate-600 leading-relaxed">
              Executing <span className="font-semibold text-slate-900">{confirmAction}</span> will immediately halt all new entries and pause the engine while preserving protective stop-loss orders on open positions.
            </p>
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setConfirmAction(null)}
                className="px-3 py-1.5 rounded-lg text-xs border border-slate-300 bg-white text-slate-700"
              >
                Cancel
              </button>
              <button
                disabled={actionBusy}
                onClick={() => triggerEmergency(confirmAction, true)}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-rose-600 text-white"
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
