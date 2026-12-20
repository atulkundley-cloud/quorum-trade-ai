"use client";

import React, { useEffect, useState } from "react";
import { Search } from "lucide-react";
import { apiFetch } from "@/lib/api";

interface SymbolItem {
  symbol: string;
  base_asset: string;
  quote_asset: string;
  asset_class?: string;
  display_name?: string;
}

export default function SymbolPicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (symbol: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [filterTab, setFilterTab] = useState("ALL");
  const [items, setItems] = useState<SymbolItem[]>([]);
  const [total, setTotal] = useState(0);

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => {
      const isAssetClass = filterTab === "FOREX" || filterTab === "COMMODITY";
      const quoteParam = filterTab === "USDT" || filterTab === "BTC" ? filterTab : "";
      const acParam = isAssetClass ? filterTab : filterTab === "ALL" ? "ALL" : "CRYPTO";
      apiFetch<{ total: number; symbols: SymbolItem[] }>(
        `/api/binance/symbols?q=${encodeURIComponent(query)}&quote=${encodeURIComponent(quoteParam)}&asset_class=${encodeURIComponent(acParam)}&limit=80`
      )
        .then((res) => {
          setItems(res.symbols || []);
          setTotal(res.total || 0);
        })
        .catch(() => {});
    }, 150);
    return () => clearTimeout(t);
  }, [open, query, filterTab]);

  return (
    <div className="relative inline-block">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="px-3 py-1.5 rounded bg-[#090d14] border border-slate-700 hover:border-emerald-500 text-xs font-semibold text-slate-100 flex items-center gap-2"
      >
        <span>{value}</span>
        <span className="text-[10px] text-slate-400">▼ All Markets</span>
      </button>

      {open && (
        <div className="absolute left-0 mt-1.5 w-80 sm:w-96 bg-[#0d131d] border border-slate-700 rounded-lg shadow-xl z-50 p-2.5 space-y-2">
          <div className="flex items-center gap-1.5 bg-[#090d14] border border-slate-700 rounded px-2 py-1">
            <Search className="w-3.5 h-3.5 text-slate-400" />
            <input
              type="text"
              autoFocus
              placeholder="Search Crypto, Forex (EURUSD), Gold (XAUUSD)..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="w-full bg-transparent text-xs text-slate-100 focus:outline-none"
            />
          </div>

          <div className="flex flex-wrap gap-1 text-[10px]">
            {[
              { id: "ALL", label: "ALL" },
              { id: "FOREX", label: "FOREX" },
              { id: "COMMODITY", label: "COMMODITY" },
              { id: "USDT", label: "CRYPTO USDT" },
              { id: "BTC", label: "BTC" },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFilterTab(tab.id)}
                className={`px-2 py-0.5 rounded font-medium ${
                  filterTab === tab.id ? "bg-emerald-700 text-white" : "bg-[#090d14] text-slate-400 border border-slate-800"
                }`}
              >
                {tab.label}
              </button>
            ))}
            <span className="ml-auto text-slate-500 self-center">{total}</span>
          </div>

          <div className="max-h-56 overflow-y-auto divide-y divide-slate-800/60">
            {items.length === 0 && (
              <div className="py-4 text-center text-[11px] text-slate-500">Searching markets...</div>
            )}
            {items.map((s) => (
              <button
                key={s.symbol}
                type="button"
                onClick={() => {
                  onChange(s.symbol);
                  setOpen(false);
                }}
                className={`w-full text-left px-2 py-1.5 text-xs flex items-center justify-between hover:bg-slate-800/60 rounded ${
                  s.symbol === value ? "text-emerald-400 font-semibold" : "text-slate-200"
                }`}
              >
                <span className="flex items-center gap-2">
                  <span>{s.symbol}</span>
                  {s.display_name && <span className="text-[10px] text-slate-400">{s.display_name}</span>}
                </span>
                <span className="text-[10px] text-slate-500">
                  {s.asset_class || "CRYPTO"} · {s.base_asset}/{s.quote_asset}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
