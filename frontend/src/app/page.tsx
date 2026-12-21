"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowLeftRight,
  ArrowRight,
  Clock,
  Cpu,
  RefreshCw,
  Sparkles,
  TrendingUp,
  Wallet,
} from "lucide-react";
import AppShell from "@/components/AppShell";
import ForexMarketDashboard from "@/components/ForexMarketDashboard";
import IndianMarketDashboard from "@/components/IndianMarketDashboard";
import LiveOpenPositions from "@/components/LiveOpenPositions";
import PriceChart from "@/components/PriceChart";
import QuickAIRecommendModal from "@/components/QuickAIRecommendModal";
import SymbolPicker from "@/components/SymbolPicker";
import TopMarketMovers from "@/components/TopMarketMovers";
import { useBinanceLiveStream } from "@/hooks/useBinanceLiveStream";
import { apiFetch, formatINR, formatNum } from "@/lib/api";

export default function DashboardPage() {
  const [summary, setSummary] = useState<any>(null);

  const loadSummary = () => {
    apiFetch("/api/dashboard/summary").then(setSummary).catch(() => {});
  };

  useEffect(() => {
    loadSummary();
  }, []);

  const activeMarket = (summary?.active_market || "CRYPTO").toUpperCase();

  if (!summary) {
    return (
      <AppShell title="Overview">
        <div className="h-64 rounded-2xl border border-slate-800 bg-[#0b1322] animate-pulse" />
      </AppShell>
    );
  }

  if (activeMarket === "INDIAN") {
    return (
      <AppShell title="Indian Market">
        <IndianMarketDashboard summary={summary} />
      </AppShell>
    );
  }

  if (activeMarket === "FOREX") {
    return (
      <AppShell title="Forex Market">
        <ForexMarketDashboard summary={summary} />
      </AppShell>
    );
  }

  return <CryptoDashboardView summary={summary} onReloadSummary={loadSummary} />;
}

function CryptoDashboardView({ summary, onReloadSummary }: { summary: any; onReloadSummary: () => void }) {
  const [recentTrades, setRecentTrades] = useState<any[]>([]);
  const [symbol, setSymbol] = useState("BTCUSDT");
  const [timeframe, setTimeframe] = useState("1m");
  const [quickOpen, setQuickOpen] = useState(false);
  const [quickSymbol, setQuickSymbol] = useState("BTCUSDT");
  const [quickTf, setQuickTf] = useState<"1m" | "3m" | "5m" | "15m">("1m");
  const [quickAutoRun, setQuickAutoRun] = useState(false);
  const live = useBinanceLiveStream(symbol, timeframe, 240);

  const loadAll = () => {
    onReloadSummary();
    apiFetch("/api/trades").then((t) => setRecentTrades((t || []).slice(0, 4))).catch(() => {});
  };

  useEffect(() => {
    apiFetch("/api/trades").then((t) => setRecentTrades((t || []).slice(0, 4))).catch(() => {});
  }, []);

  const enabledAIs = (summary?.ai_statuses || []).filter((a: any) => a.enabled);
  const consensus = summary?.last_consensus;
  const coreDecision = consensus?.final_decision || "WAIT";
  const alignedLabel = consensus
    ? `${consensus.agreement_count} / ${enabledAIs.length || 1} ${consensus.unanimous ? "ALIGNED" : "MIXED"}`
    : `${enabledAIs.length} ENABLED`;

  return (
    <AppShell title="Overview">
      <div className="space-y-4">
        {/* Hero Header */}
        <div className="flex flex-wrap items-end justify-between gap-4 pb-1">
          <div>
            <div className="text-[9px] font-bold uppercase tracking-[2px] text-[#54f0bd]">
              MULTI-MODEL INTELLIGENCE · {summary?.trading_mode || "PAPER"} TERMINAL
            </div>
            <h1 className="text-2xl sm:text-[27px] font-bold tracking-tight text-[#edf5ff] mt-1">
              Good morning, Trader<span className="text-[#54f0bd]">.</span>
            </h1>
            <p className="text-[11px] text-[#8294ad] mt-0.5">
              Your trading desk is ready. Real-time Binance Spot feed &amp; enabled AI consensus at a glance.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setQuickSymbol(symbol);
                setQuickTf((["1m", "3m", "5m", "15m"].includes(timeframe) ? timeframe : "1m") as any);
                setQuickAutoRun(false);
                setQuickOpen(true);
              }}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[9px] bg-gradient-to-r from-[#1e9d87] to-[#287fc5] text-[11px] font-bold text-white shadow-[0_6px_22px_rgba(28,156,135,0.35)] hover:opacity-95"
            >
              <Sparkles className="w-3.5 h-3.5" />
              QUICK AI RECOMMENDATION
            </button>
            <button
              onClick={loadAll}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[9px] border border-[#2a405c] bg-[#14243a] hover:border-[#5c88ae] text-[11px] text-[#cfe0f4] transition-all"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Refresh Desk
            </button>
            <Link
              href="/ai-monitor"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-[9px] border border-[#2a405c] bg-[#14243a] hover:border-[#54f0bd] text-[11px] font-semibold text-[#cfe0f4]"
            >
              <Cpu className="w-3.5 h-3.5 text-[#54f0bd]" />
              AI Consensus
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>

        {/* 4 Primary Stat Cards */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
          <StatCard
            label="Portfolio value"
            icon={<TrendingUp className="w-3.5 h-3.5" />}
            iconColor="text-[#54f0bd]"
            glow="#54f0bd"
            value={formatINR(summary?.portfolio_value_inr)}
            foot={
              <span className="flex items-center justify-between gap-2">
                <span className="truncate">
                  <span className="text-[#54f0bd]">{summary?.account_label || "Demo Wallet"}</span>
                  <span className="text-[#8294ad]"> · Avail {formatINR(summary?.available_capital_inr)}</span>
                </span>
                {summary?.selected_wallet !== "BINANCE" && (
                  <Link href="/paper-trading" className="text-[10px] font-semibold text-[#54f0bd] hover:underline shrink-0">
                    + Funds
                  </Link>
                )}
              </span>
            }
          />
          <StatCard
            label="Today's net P&L"
            icon={<Clock className="w-3.5 h-3.5" />}
            glow="#54f0bd"
            value={formatINR(summary?.today_realised_pnl_inr)}
            valueColor={Number(summary?.today_realised_pnl_inr) >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}
            foot={`Unrealised: ${formatINR(summary?.today_unrealised_pnl_inr)}`}
          />
          <StatCard
            label="Capital deployed"
            icon={<Wallet className="w-3.5 h-3.5" />}
            glow="#61c8ff"
            value={formatINR(summary?.used_capital_inr)}
            foot={`${formatNum(summary?.capital_utilisation_pct, 1)}% utilisation`}
          />
          <StatCard
            label="Total trades"
            icon={<ArrowLeftRight className="w-3.5 h-3.5" />}
            glow="#a78bfa"
            value={`${summary?.total_trades ?? 0}`}
            foot={`${summary?.winning_trades ?? 0} winning · ${summary?.losing_trades ?? 0} losing (${formatNum(summary?.win_rate_pct, 1)}%)`}
          />
        </div>

        {/* Binance Account Details (shown when Binance Wallet is selected) */}
        {summary?.selected_wallet === "BINANCE" && (
          <div className="nt-ai-card p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-xs font-semibold uppercase tracking-wider text-[#54f0bd]">
                  Connected Binance Account Details
                </h2>
                {summary?.binance_account_details && (
                  <div className="text-[11px] text-[#8294ad] mt-1 flex flex-wrap gap-3">
                    <span>Env: <strong className="text-[#edf5ff]">{summary.binance_account_details.environment}</strong></span>
                    <span>Key: <strong className="text-[#edf5ff]">{summary.binance_account_details.key_mask}</strong></span>
                    <span>Type: <strong className="text-[#edf5ff]">{summary.binance_account_details.account_type}</strong></span>
                    <span>Trade: <strong className="text-[#54f0bd]">{summary.binance_account_details.can_trade ? "Enabled" : "Disabled"}</strong></span>
                    <span>Withdrawals: <strong className="text-[#54f0bd]">{summary.binance_account_details.withdrawal_disabled_verified ? "Disabled (Safe)" : "Check"}</strong></span>
                  </div>
                )}
              </div>
              <span className="text-xs font-semibold text-[#edf5ff] tabular-nums">
                Spot Free USDT: {formatNum(summary?.actual_usdt_free, 4)} USDT
              </span>
            </div>
            {summary?.binance_fetch_error && (
              <div className="text-xs text-[#ff718e]">Error: {summary.binance_fetch_error}</div>
            )}
            <div className="flex flex-wrap gap-2">
              {(summary?.actual_spot_balances || []).map((b: any, idx: number) => (
                <div key={`${b.asset}-${b.wallet_type || idx}`} className="px-3 py-1.5 rounded-lg bg-[#080d18]/80 border border-[#28534d] text-xs tabular-nums">
                  <span className="font-semibold text-[#edf5ff]">{b.display_asset || b.asset}</span>{" "}
                  <span className="text-[10px] text-[#8294ad]">({b.wallet_type || "SPOT"})</span>:{" "}
                  <span className="text-[#54f0bd]">{formatNum(b.free, 6)}</span>
                </div>
              ))}
            </div>
            {summary?.actual_usdt_free === 0 && (summary?.actual_spot_balances || []).some((b: any) => b.asset === "LDUSDT" && b.free > 0) && (
              <div className="text-[11px] text-[#f8c66b]">
                Note: Your USDT is currently in Binance Simple Earn (LDUSDT). Redeem it to Spot Wallet in Binance to allow Spot auto-trading.
              </div>
            )}
          </div>
        )}

        {/* Main Grid: Market Pulse + Orbit AI Consensus Engine */}
        <div className="grid grid-cols-1 xl:grid-cols-[1.65fr_1fr] gap-3.5">
          {/* Market Pulse Card */}
          <div className="nt-card p-4 sm:p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <h3 className="text-xs font-semibold text-[#edf5ff]">
                  Market pulse <span className="text-[#8294ad] font-normal">/</span>
                </h3>
                <SymbolPicker value={symbol} onChange={setSymbol} />
              </div>
              <div className="flex items-center gap-1">
                {["1m", "5m", "15m"].map((tf) => (
                  <button
                    key={tf}
                    onClick={() => setTimeframe(tf)}
                    className={`px-2.5 py-1 rounded-full text-[10px] font-semibold border transition-colors ${
                      timeframe === tf
                        ? "border-[#54f0bd]/60 bg-[#123b34]/70 text-[#54f0bd]"
                        : "border-[#29415b] bg-[#101e30] text-[#8294ad] hover:text-white"
                    }`}
                  >
                    {tf.toUpperCase()}
                  </button>
                ))}
              </div>
            </div>

            {live.price > 0 && (
              <div className="flex flex-wrap items-baseline gap-3 tabular-nums">
                <strong
                  className={`text-2xl font-bold tracking-tight ${
                    live.price > live.prevPrice
                      ? "text-[#54f0bd]"
                      : live.price < live.prevPrice
                      ? "text-[#ff718e]"
                      : "text-[#edf5ff]"
                  }`}
                >
                  {formatINR(symbol.toUpperCase() === "USDINR" ? live.price : live.price * live.usdinrRate)}
                </strong>
                {symbol.toUpperCase() !== "USDINR" && (
                  <span className="text-sm font-semibold text-[#8294ad]">
                    ${live.price < 10 ? formatNum(live.price, 4) : formatNum(live.price, 2)}
                  </span>
                )}
                <span className={`text-[11px] font-semibold ${live.priceChangePct >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}`}>
                  {live.priceChangePct >= 0 ? "▲" : "▼"} {formatNum(Math.abs(live.priceChangePct), 2)}% today
                </span>
                <span
                  className={`text-[10px] px-2 py-0.5 rounded-full border ${
                    live.wsConnected
                      ? "border-[#267c63] bg-[#123b34]/60 text-[#54f0bd]"
                      : "border-[#29415b] bg-[#101e30] text-[#8294ad]"
                  }`}
                >
                  {live.wsConnected ? (
                    <span className="inline-flex items-center gap-1.5">
                      <span className="w-1.5 h-1.5 rounded-full bg-[#54f0bd] animate-pulse" />
                      REAL-TIME WS
                      {live.lastTickMs
                        ? ` · ${new Date(live.lastTickMs).toLocaleTimeString([], { hour12: false })}.${String(live.lastTickMs % 1000).padStart(3, "0")}`
                        : ""}
                    </span>
                  ) : (
                    "CONNECTING WS..."
                  )}
                </span>
              </div>
            )}

            <PriceChart candles={live.candles} livePrice={live.price} height={240} />
          </div>

          {/* Orbit AI Consensus Engine Card */}
          <div className="nt-ai-card p-4 sm:p-5 flex flex-col justify-between">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold text-[#edf5ff]">AI consensus engine</h3>
              <span className="text-[9px] font-semibold px-2.5 py-1 rounded-full border border-[#267c63] bg-[#123b34]/50 text-[#54f0bd]">
                {alignedLabel}
              </span>
            </div>

            {/* Orbit Animation Core */}
            <div className="relative h-[168px] grid place-items-center my-2">
              <div className="absolute w-[150px] h-[150px] rounded-full border border-[#327b6a66] animate-orbit">
                <span className="absolute inset-[13px] rounded-full border border-dashed border-[#4ac5a044]" />
                <span className="absolute -inset-2 rounded-full border border-[#57d6ff33]" />
              </div>

              <div className="relative z-10 w-[100px] h-[100px] rounded-full grid place-items-center text-center bg-[radial-gradient(circle_at_35%_25%,#235c5c,#102a3a_68%)] border border-[#4bcaa188] animate-breathe">
                <div>
                  <b className="block text-base text-[#54f0bd] tracking-wider">{coreDecision}</b>
                  <small className="text-[8px] text-[#a7c9c6] tracking-wider uppercase">
                    {consensus?.unanimous ? "UNANIMOUS" : "STANDBY"}
                  </small>
                </div>
              </div>

              {/* Orbiting Nodes for Enabled AIs */}
              {enabledAIs.slice(0, 4).map((ai: any, i: number) => {
                const posClasses = [
                  "top-0 left-1/2 -translate-x-1/2",
                  "right-[calc(50%-89px)] top-[66px]",
                  "bottom-0 left-1/2 -translate-x-1/2",
                  "left-[calc(50%-89px)] top-[66px]",
                ];
                return (
                  <div
                    key={ai.provider_key}
                    title={`${ai.display_name}: ${ai.status}`}
                    className={`absolute z-20 px-2 h-6 rounded-full flex items-center gap-1 text-[9px] font-semibold tracking-wide bg-[#112736] border border-[#3a808a] text-[#e5ffff] shadow-[0_0_12px_rgba(82,217,207,0.2)] ${posClasses[i]}`}
                  >
                    <span
                      className={`w-1.5 h-1.5 rounded-full ${
                        ai.status === "CONNECTED" ? "bg-[#54f0bd]" : "bg-[#f8c66b]"
                      }`}
                    />
                    {ai.display_name.split(" ")[0]}
                  </div>
                );
              })}
            </div>

            {/* Enabled AI Model Pills */}
            <div className="grid grid-cols-2 gap-2">
              {enabledAIs.map((ai: any) => (
                <div
                  key={ai.provider_key}
                  className="flex items-center justify-between bg-[#102c30a6] border border-[#28534d] rounded-lg px-2.5 py-2 text-[10px]"
                >
                  <span className="flex items-center gap-1.5 text-[#edf5ff] min-w-0">
                    <Cpu className="w-3.5 h-3.5 text-[#54f0bd] shrink-0" />
                    <span className="truncate">{ai.display_name.split(" ")[0]}</span>
                  </span>
                  <b className={`text-[9px] ${ai.status === "CONNECTED" ? "text-[#54f0bd]" : "text-[#f8c66b]"}`}>
                    {ai.status === "CONNECTED" ? "READY" : ai.status}
                  </b>
                </div>
              ))}
            </div>

            <div className="mt-3 text-[9px] text-[#d7bd86] border border-[#5a482c] bg-[#30271988] px-3 py-2 rounded-[9px]">
              {consensus?.rejection_reason ||
                "Only enabled AIs are required to agree. Independent Strategy & Risk approval required before order execution."}
            </div>
          </div>
        </div>

        {/* Bottom Grid: Recent Executions + Risk Guardrails */}
        <div className="grid grid-cols-1 lg:grid-cols-[1.45fr_1fr] gap-3.5">
          {/* Recent Executions */}
          <div className="nt-card p-4 sm:p-5">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-xs font-semibold text-[#edf5ff]">Recent executions</h3>
              <Link
                href="/trades"
                className="px-3 py-1.5 rounded-[9px] border border-[#2a405c] bg-[#14243a] text-[10px] text-[#cfe0f4] hover:border-[#5c88ae]"
              >
                View history →
              </Link>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse tabular-nums">
                <thead>
                  <tr className="text-[9px] tracking-[0.8px] text-[#7086a1] border-b border-[#24364d]">
                    <th className="py-2 pr-2 font-semibold">ASSET</th>
                    <th className="py-2 pr-2 font-semibold">SIDE</th>
                    <th className="py-2 pr-2 font-semibold">ENTRY</th>
                    <th className="py-2 pr-2 font-semibold">NET P&amp;L</th>
                    <th className="py-2 font-semibold">STATUS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1d2c42] text-[11px]">
                  {recentTrades.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-6 text-center text-[#8294ad]">
                        No closed trades yet. Enable AI(s) and click Resume Engine to begin.
                      </td>
                    </tr>
                  )}
                  {recentTrades.map((t) => (
                    <tr key={t.id}>
                      <td className="py-2.5 pr-2 font-semibold text-[#edf5ff]">{t.symbol}</td>
                      <td className={`py-2.5 pr-2 font-semibold ${t.side === "BUY" ? "text-[#54f0bd]" : "text-[#ff718e]"}`}>
                        {t.side}
                      </td>
                      <td className="py-2.5 pr-2">${formatNum(t.entry_price, 4)}</td>
                      <td className={`py-2.5 pr-2 font-semibold ${t.net_pnl_inr >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}`}>
                        {formatINR(t.net_pnl_inr)}
                      </td>
                      <td className="py-2.5">
                        <span className="text-[9px] px-2 py-0.5 rounded bg-[#143b32] text-[#54f0bd]">
                          {t.execution_status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Risk Guardrails */}
          <div className="nt-card p-4 sm:p-5 flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-2">
                <h3 className="text-xs font-semibold text-[#edf5ff]">Risk guardrails</h3>
                <span className="text-[9px] text-[#8294ad]">TODAY</span>
              </div>

              <RiskBar
                label="Daily loss used"
                value={`${formatINR(summary?.daily_loss_used_inr)} / ${formatINR(summary?.daily_loss_limit_inr)}`}
                pct={summary?.daily_loss_usage_pct ?? 0}
              />
              <RiskBar
                label="Active positions"
                value={`${summary?.active_positions_count ?? 0} open`}
                pct={Math.min(((summary?.active_positions_count ?? 0) / 2) * 100, 100)}
              />
              <RiskBar
                label="Capital utilisation"
                value={`${formatNum(summary?.capital_utilisation_pct, 1)}% / 70%`}
                pct={Math.min(((summary?.capital_utilisation_pct ?? 0) / 70) * 100, 100)}
                gold
              />
            </div>

            <div className="mt-4 text-[9px] text-[#d7bd86] border border-[#5a482c] bg-[#30271988] px-3 py-2 rounded-[9px]">
              Independent risk engine can veto any AI-approved signal if daily loss or exposure limits are reached.
            </div>
          </div>
        </div>

        {/* Live Open Trades & Real-Time Net Unrealized P&L */}
        <LiveOpenPositions compact onPositionsChanged={loadAll} />

        {/* Top 5 Market Movers & Scalping Opportunities */}
        <TopMarketMovers
          onQuickAnalyze={(sym, tf) => {
            setQuickSymbol(sym);
            setQuickTf(tf);
            setQuickAutoRun(true);
            setQuickOpen(true);
          }}
        />
      </div>

      <QuickAIRecommendModal
        open={quickOpen}
        initialSymbol={quickSymbol}
        initialTimeframe={quickTf}
        autoRun={quickAutoRun}
        onClose={() => setQuickOpen(false)}
        onTradeExecuted={loadAll}
      />
    </AppShell>
  );
}

function StatCard({
  label,
  icon,
  iconColor = "text-[#8294ad]",
  glow,
  value,
  valueColor = "text-[#edf5ff]",
  foot,
}: {
  label: string;
  icon: React.ReactNode;
  iconColor?: string;
  glow: string;
  value: string;
  valueColor?: string;
  foot: React.ReactNode;
}) {
  return (
    <div className="nt-card p-4">
      <div
        className="pointer-events-none absolute w-28 h-28 rounded-full -right-12 -top-14 blur-2xl opacity-15"
        style={{ background: glow }}
      />
      <div className="flex items-center justify-between text-[10px] text-[#8ca0b9]">
        <span>{label}</span>
        <span className={iconColor}>{icon}</span>
      </div>
      <div className={`text-xl sm:text-2xl font-bold tracking-tight tabular-nums mt-2 mb-1 ${valueColor}`}>
        {value}
      </div>
      <div className="text-[10px] text-[#8294aa] truncate">{foot}</div>
    </div>
  );
}

function RiskBar({
  label,
  value,
  pct,
  gold = false,
}: {
  label: string;
  value: string;
  pct: number;
  gold?: boolean;
}) {
  return (
    <div className="mt-3">
      <div className="flex justify-between text-[10px] mb-1.5">
        <span className="text-[#a8bad0]">{label}</span>
        <b className="text-[#edf5ff] tabular-nums">{value}</b>
      </div>
      <div className="h-1.5 rounded-full bg-[#25364d] overflow-hidden">
        <div
          className={`h-full rounded-full animate-bar-in ${
            gold
              ? "bg-gradient-to-r from-[#d49b43] to-[#f8d17b]"
              : "bg-gradient-to-r from-[#37d9ad] to-[#6fc9ff]"
          }`}
          style={{ width: `${Math.max(4, Math.min(pct, 100))}%` }}
        />
      </div>
    </div>
  );
}
