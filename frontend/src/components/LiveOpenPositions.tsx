"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { apiFetch, formatINR, formatNum } from "@/lib/api";
import { useMultiSymbolTicker } from "@/hooks/useMultiSymbolTicker";

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  if (m < 60) return `${m}m ${s}s`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

export default function LiveOpenPositions({
  compact = false,
  onPositionsChanged,
}: {
  compact?: boolean;
  onPositionsChanged?: () => void;
}) {
  const [positions, setPositions] = useState<any[]>([]);
  const [nowMs, setNowMs] = useState<number>(Date.now());
  const [closingId, setClosingId] = useState<number | null>(null);
  const [expandedId, setExpandedId] = useState<number | null>(null);

  const load = () => {
    apiFetch<any[]>("/api/positions?status=OPEN").then(setPositions).catch(() => {});
  };

  useEffect(() => {
    load();
    const poll = setInterval(load, 15000);
    const clk = setInterval(() => setNowMs(Date.now()), 1000);
    return () => {
      clearInterval(poll);
      clearInterval(clk);
    };
  }, []);

  const symbols = useMemo(() => positions.map((p) => p.symbol), [positions]);
  const { ticks, wsConnected, lastUpdateMs } = useMultiSymbolTicker(symbols);

  const closePos = async (id: number) => {
    if (!confirm("Close this open position at current live market price?")) return;
    setClosingId(id);
    try {
      await apiFetch(`/api/positions/${id}/close`, { method: "POST" });
      load();
      onPositionsChanged?.();
    } catch (err: any) {
      alert(err.message || "Failed to close position");
    } finally {
      setClosingId(null);
    }
  };

  return (
    <div className="nt-card p-4 sm:p-5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <h3 className="text-xs font-semibold text-[#edf5ff]">Live Open Trades &amp; Real-Time P&amp;L</h3>
          <span
            className={`text-[10px] px-2 py-0.5 rounded-full border inline-flex items-center gap-1.5 ${
              wsConnected
                ? "border-[#267c63] bg-[#123b34]/60 text-[#54f0bd]"
                : "border-[#29415b] bg-[#101e30] text-[#8294ad]"
            }`}
          >
            <span className={`w-1.5 h-1.5 rounded-full ${wsConnected ? "bg-[#54f0bd] animate-pulse" : "bg-[#8294ad]"}`} />
            {wsConnected
              ? `LIVE WS${lastUpdateMs ? ` · ${new Date(lastUpdateMs).toLocaleTimeString([], { hour12: false })}` : ""}`
              : positions.length > 0
              ? "CONNECTING WS..."
              : "STANDBY"}
          </span>
        </div>
        {compact && (
          <Link href="/positions" className="text-[11px] text-[#54f0bd] hover:underline">
            View all positions →
          </Link>
        )}
      </div>

      {/* Mobile Expandable Cards (Zero Horizontal Scroll) */}
      <div className="md:hidden space-y-2.5">
        {positions.length === 0 && (
          <div className="py-5 text-center text-xs text-[#7f93ad]">
            No open trades right now. Open positions will stream live prices and net unrealized P&amp;L here.
          </div>
        )}
        {positions.map((p) => {
          const tick = ticks[p.symbol];
          const livePx = tick ? tick.price : p.current_price;
          const prevPx = tick ? tick.prevPrice : livePx;
          const rate = p.usdinr_rate || 92.31;
          const investedUsdt = p.invested_usdt ?? p.entry_price * p.quantity;
          const costBasisUsdt = p.cost_basis_usdt ?? investedUsdt * 1.001;
          const currentValueUsdt = livePx * p.quantity;
          const estExitFeeUsdt = currentValueUsdt * 0.001;
          const netPnlUsdt = currentValueUsdt - costBasisUsdt - estExitFeeUsdt;
          const netPnlInr = netPnlUsdt * rate;
          const pnlPct = costBasisUsdt > 0 ? (netPnlUsdt / costBasisUsdt) * 100 : 0;
          const openedMs = new Date(p.opened_at).getTime();
          const durSecs = Math.max(0, Math.floor((nowMs - openedMs) / 1000));
          const isOpen = expandedId === p.id;

          return (
            <div key={p.id} className="rounded-xl border border-[#25364d] bg-[#090d14] p-3 space-y-2 tabular-nums">
              <div
                onClick={() => setExpandedId(isOpen ? null : p.id)}
                className="flex items-center justify-between gap-2 cursor-pointer"
              >
                <div className="min-w-0">
                  <div className="font-bold text-sm text-[#edf5ff] truncate">{p.symbol}</div>
                  <div className="text-[10px] text-[#8294ad]">
                    Entry ${formatNum(p.entry_price, 4)} · Live{" "}
                    <span className={livePx > prevPx ? "text-[#54f0bd]" : livePx < prevPx ? "text-[#ff718e]" : "text-[#edf5ff]"}>
                      ${formatNum(livePx, 4)}
                    </span>
                  </div>
                </div>
                <div className="text-right shrink-0">
                  <div className={`text-sm font-bold ${netPnlInr >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}`}>
                    {formatINR(netPnlInr)}
                  </div>
                  <div className={`text-[10px] font-semibold ${netPnlInr >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}`}>
                    {pnlPct >= 0 ? "+" : ""}{formatNum(pnlPct, 2)}% · {isOpen ? "Hide" : "Details"}
                  </div>
                </div>
              </div>

              {isOpen && (
                <div className="pt-2 border-t border-[#1a293d] grid grid-cols-2 gap-2 text-[11px]">
                  <div><span className="text-[#8294ad]">Qty:</span> <span className="text-[#edf5ff]">{formatNum(p.quantity, 6)}</span></div>
                  <div><span className="text-[#8294ad]">Duration:</span> <span className="text-[#edf5ff]">{formatDuration(durSecs)}</span></div>
                  <div><span className="text-[#8294ad]">Invested:</span> <span className="text-[#edf5ff]">{formatINR(investedUsdt * rate)}</span></div>
                  <div><span className="text-[#8294ad]">Value:</span> <span className="text-[#edf5ff]">{formatINR(currentValueUsdt * rate)}</span></div>
                  <div><span className="text-[#8294ad]">SL:</span> <span className="text-[#ff718e]">${formatNum(p.stop_loss_price, 4)}</span></div>
                  <div><span className="text-[#8294ad]">TP:</span> <span className="text-[#54f0bd]">${formatNum(p.take_profit_price, 4)}</span></div>
                  <div className="col-span-2 pt-1">
                    <button
                      onClick={() => closePos(p.id)}
                      disabled={closingId === p.id}
                      className="w-full py-2 rounded-lg bg-[#14243a] border border-[#2a405c] hover:border-[#ff718e] text-xs font-semibold text-[#ff9aac] disabled:opacity-50"
                    >
                      {closingId === p.id ? "Closing..." : "Close Position at Market"}
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Desktop Table */}
      <div className="hidden md:block overflow-x-auto">
        <table className="w-full text-xs text-left tabular-nums">
          <thead className="text-[10px] uppercase tracking-wider text-[#8294ad] border-b border-[#25364d]">
            <tr>
              <th className="py-2 pr-3">Pair</th>
              <th className="py-2 pr-3">Entry</th>
              <th className="py-2 pr-3">Live Price</th>
              <th className="py-2 pr-3">Qty</th>
              <th className="py-2 pr-3">Invested</th>
              <th className="py-2 pr-3">Value</th>
              <th className="py-2 pr-3">Net Unrealized P&amp;L</th>
              <th className="py-2 pr-3">SL / TP</th>
              <th className="py-2 pr-3">Duration</th>
              <th className="py-2">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1a293d]">
            {positions.length === 0 && (
              <tr>
                <td colSpan={10} className="py-6 text-center text-[#7f93ad]">
                  No open trades right now. Open positions will stream live prices and net unrealized P&amp;L here.
                </td>
              </tr>
            )}
            {positions.map((p) => {
              const tick = ticks[p.symbol];
              const livePx = tick ? tick.price : p.current_price;
              const prevPx = tick ? tick.prevPrice : livePx;
              const rate = p.usdinr_rate || 92.31;
              const investedUsdt = p.invested_usdt ?? p.entry_price * p.quantity;
              const costBasisUsdt = p.cost_basis_usdt ?? investedUsdt * 1.001;
              const currentValueUsdt = livePx * p.quantity;
              const estExitFeeUsdt = currentValueUsdt * 0.001;
              const netPnlUsdt = currentValueUsdt - costBasisUsdt - estExitFeeUsdt;
              const netPnlInr = netPnlUsdt * rate;
              const pnlPct = costBasisUsdt > 0 ? (netPnlUsdt / costBasisUsdt) * 100 : 0;
              const openedMs = new Date(p.opened_at).getTime();
              const durSecs = Math.max(0, Math.floor((nowMs - openedMs) / 1000));

              return (
                <tr key={p.id} className="hover:bg-[#101e30]/60 transition-colors">
                  <td className="py-2.5 pr-3">
                    <div className="font-semibold text-[#edf5ff]">{p.symbol}</div>
                    <div className="text-[10px] text-[#8294ad]">{p.mode} · {p.status}</div>
                  </td>
                  <td className="py-2.5 pr-3 text-[#cfe0f4]">${formatNum(p.entry_price, 4)}</td>
                  <td
                    className={`py-2.5 pr-3 font-semibold transition-colors ${
                      livePx > prevPx ? "text-[#54f0bd]" : livePx < prevPx ? "text-[#ff718e]" : "text-[#edf5ff]"
                    }`}
                  >
                    ${formatNum(livePx, 4)}
                  </td>
                  <td className="py-2.5 pr-3 text-[#cfe0f4]">{formatNum(p.quantity, 6)}</td>
                  <td className="py-2.5 pr-3 text-[#cfe0f4]">{formatINR(investedUsdt * rate)}</td>
                  <td className="py-2.5 pr-3 text-[#edf5ff]">{formatINR(currentValueUsdt * rate)}</td>
                  <td className={`py-2.5 pr-3 font-bold ${netPnlInr >= 0 ? "text-[#54f0bd]" : "text-[#ff718e]"}`}>
                    {formatINR(netPnlInr)}{" "}
                    <span className="text-[10px] font-medium">
                      ({pnlPct >= 0 ? "+" : ""}{formatNum(pnlPct, 2)}%)
                    </span>
                  </td>
                  <td className="py-2.5 pr-3 text-[11px]">
                    <span className="text-[#ff718e]">${formatNum(p.stop_loss_price, 2)}</span> /{" "}
                    <span className="text-[#54f0bd]">${formatNum(p.take_profit_price, 2)}</span>
                  </td>
                  <td className="py-2.5 pr-3 text-[#8294ad]">{formatDuration(durSecs)}</td>
                  <td className="py-2.5">
                    <button
                      onClick={() => closePos(p.id)}
                      disabled={closingId === p.id}
                      className="px-2.5 py-1 rounded bg-[#14243a] border border-[#2a405c] hover:border-[#ff718e] hover:text-[#ff718e] text-[11px] text-[#cfe0f4] disabled:opacity-50"
                    >
                      {closingId === p.id ? "Closing..." : "Close"}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
