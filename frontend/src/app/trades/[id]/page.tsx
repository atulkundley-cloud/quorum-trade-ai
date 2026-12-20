"use client";

import React, { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import AppShell from "@/components/AppShell";
import { apiFetch, formatINR, formatNum } from "@/lib/api";

export default function TradeDetailPage() {
  const params = useParams();
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    if (params?.id) {
      apiFetch(`/api/trades/${params.id}`).then(setData).catch(() => {});
    }
  }, [params?.id]);

  if (!data) {
    return (
      <AppShell title="Trade Details">
        <div className="text-xs text-slate-400">Loading trade details...</div>
      </AppShell>
    );
  }

  const { trade, consensus } = data;

  return (
    <AppShell title={`Trade #${trade.id} — ${trade.symbol}`}>
      <div className="space-y-4 max-w-4xl">
        <Link href="/trades" className="text-xs text-emerald-400 hover:underline">
          ← Back to Trade History
        </Link>

        <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-5 grid grid-cols-2 md:grid-cols-4 gap-4 text-xs tabular-nums">
          <div><span className="text-slate-400 block">Mode</span><span className="font-semibold">{trade.mode}</span></div>
          <div><span className="text-slate-400 block">Pair</span><span className="font-semibold">{trade.symbol}</span></div>
          <div><span className="text-slate-400 block">Entry Price</span><span>{formatNum(trade.entry_price, 6)}</span></div>
          <div><span className="text-slate-400 block">Exit Price</span><span>{formatNum(trade.exit_price, 6)}</span></div>
          <div><span className="text-slate-400 block">Quantity</span><span>{formatNum(trade.quantity, 6)}</span></div>
          <div><span className="text-slate-400 block">Fees</span><span>{formatINR(trade.fees_inr)}</span></div>
          <div><span className="text-slate-400 block">Gross P&L</span><span>{formatINR(trade.gross_pnl_inr)}</span></div>
          <div>
            <span className="text-slate-400 block">Net P&L</span>
            <span className={`font-semibold ${trade.net_pnl_inr >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
              {formatINR(trade.net_pnl_inr)} ({formatNum(trade.r_multiple, 2)}R)
            </span>
          </div>
        </div>

        {consensus && (
          <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-4 space-y-2 text-xs">
            <h2 className="font-semibold text-slate-200">AI Consensus Snapshot</h2>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
              <div>Gemini: {consensus.gemini_decision}</div>
              <div>DeepSeek: {consensus.deepseek_decision}</div>
              <div>OpenAI: {consensus.openai_decision}</div>
              <div>Claude: {consensus.anthropic_decision}</div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
