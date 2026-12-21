"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { BRANDING } from "@/config/branding";

type MarketKey = "INDIAN" | "FOREX" | "CRYPTO";

interface MarketCardConfig {
  key: MarketKey;
  title: string;
  subtitle: string;
  badge: string;
  accent: string;
  borderAccent: string;
  instruments: string[];
  highlights: string[];
}

const MARKET_CARDS: MarketCardConfig[] = [
  {
    key: "INDIAN",
    title: "Indian Stock Market",
    subtitle: "NSE & BSE Index Options, Option Chain Analytics & Quantitative Signals",
    badge: "NSE / BSE",
    accent: "from-amber-500/20 to-orange-500/5 text-amber-300 border-amber-500/30",
    borderAccent: "hover:border-amber-400/60",
    instruments: ["NIFTY 50", "BANK NIFTY", "SENSEX", "FINNIFTY", "INDIA VIX"],
    highlights: [
      "Live Option Chain, Greeks, PCR & Max Pain",
      "BUY CE / BUY PE / NO TRADE AI Signals",
      "Scalping, Intraday & Positional Styles",
    ],
  },
  {
    key: "FOREX",
    title: "Forex Market",
    subtitle: "Global Currency Pairs, Live Bid/Ask Spreads & Session Intelligence",
    badge: "FX MAJORS",
    accent: "from-sky-500/20 to-blue-500/5 text-sky-300 border-sky-500/30",
    borderAccent: "hover:border-sky-400/60",
    instruments: ["EUR/USD", "GBP/USD", "USD/JPY", "USD/CHF", "AUD/USD", "USD/CAD", "NZD/USD"],
    highlights: [
      "Tokyo, London & New York Session Tracking",
      "Pip-Based Stop-Loss & Target Validation",
      "Isolated USD Paper Trading Account",
    ],
  },
  {
    key: "CRYPTO",
    title: "Cryptocurrency Market",
    subtitle: "24/7 Binance Spot Liquidity, Multi-AI Unanimous Consensus & Scalping",
    badge: "SPOT 24/7",
    accent: "from-emerald-500/20 to-teal-500/5 text-emerald-300 border-emerald-500/30",
    borderAccent: "hover:border-emerald-400/60",
    instruments: ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "XRP/USDT"],
    highlights: [
      "4-AI Unanimous Consensus Engine",
      "Top 5 Movers, Fluctuation & Live Spot WS",
      "Demo & Real Binance Spot Integration",
    ],
  },
];

export default function SelectMarketPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [selecting, setSelecting] = useState<MarketKey | null>(null);
  const [activeMarket, setActiveMarket] = useState<string>("CRYPTO");
  const [enabledGlobal, setEnabledGlobal] = useState<Record<string, boolean>>({
    INDIAN: true,
    FOREX: true,
    CRYPTO: true,
  });
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const token = typeof window !== "undefined" ? localStorage.getItem("qt_token") : null;
    if (!token) {
      router.replace("/login");
      return;
    }
    apiFetch<any>("/api/markets/state")
      .then((res) => {
        if (res.active_market) setActiveMarket(res.active_market);
        if (Array.isArray(res.global_markets)) {
          const map: Record<string, boolean> = {};
          res.global_markets.forEach((m: any) => {
            map[m.market_type] = Boolean(m.enabled);
          });
          setEnabledGlobal((prev) => ({ ...prev, ...map }));
        }
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [router]);

  const handleSelect = async (mkt: MarketKey) => {
    if (!enabledGlobal[mkt]) return;
    setSelecting(mkt);
    setError(null);
    try {
      await apiFetch("/api/markets/select", {
        method: "POST",
        body: JSON.stringify({ market_type: mkt }),
      });
      if (typeof window !== "undefined") {
        localStorage.setItem("qt_active_market", mkt);
      }
      router.replace("/");
    } catch (err: any) {
      setError(err?.message || "Failed to select market.");
      setSelecting(null);
    }
  };

  return (
    <div className="min-h-screen bg-[#060911] text-slate-100 flex flex-col items-center justify-center px-4 py-10">
      <div className="max-w-5xl w-full space-y-8">
        <div className="text-center space-y-3">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-slate-900 border border-slate-800 text-xs font-medium text-sky-400">
            <span className="w-2 h-2 rounded-full bg-sky-400 animate-pulse" />
            {BRANDING.appName} — Multi-Market Intelligence
          </div>
          <h1 className="text-2xl sm:text-4xl font-semibold tracking-tight text-white">
            Choose Your Trading Market
          </h1>
          <p className="text-sm sm:text-base text-slate-400 max-w-2xl mx-auto">
            Select your primary market workspace. Each market operates with isolated data, dedicated technical indicators, and its own AI analysis engine. You can switch markets anytime from the top bar.
          </p>
        </div>

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300 text-center">
            {error}
          </div>
        )}

        {loading ? (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {[1, 2, 3].map((i) => (
              <div key={i} className="h-80 rounded-2xl bg-slate-900/60 border border-slate-800 animate-pulse" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {MARKET_CARDS.map((card) => {
              const isEnabled = enabledGlobal[card.key] !== false;
              const isCurrent = activeMarket === card.key;
              return (
                <div
                  key={card.key}
                  className={`flex flex-col justify-between rounded-2xl border bg-[#0c1220] p-6 transition-all duration-200 ${
                    isEnabled ? `${card.borderAccent} border-slate-800` : "border-slate-900 opacity-50"
                  }`}
                >
                  <div className="space-y-4">
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`px-2.5 py-1 rounded-md text-[11px] font-semibold tracking-wider border bg-gradient-to-br ${card.accent}`}
                      >
                        {card.badge}
                      </span>
                      {isCurrent && (
                        <span className="text-[11px] font-medium text-slate-400 px-2 py-0.5 rounded bg-slate-800/80">
                          Last Active
                        </span>
                      )}
                    </div>

                    <div>
                      <h2 className="text-lg font-semibold text-white">{card.title}</h2>
                      <p className="text-xs text-slate-400 mt-1 leading-relaxed">{card.subtitle}</p>
                    </div>

                    <div className="flex flex-wrap gap-1.5">
                      {card.instruments.map((inst) => (
                        <span
                          key={inst}
                          className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-[11px] font-mono text-slate-300"
                        >
                          {inst}
                        </span>
                      ))}
                    </div>

                    <ul className="space-y-2 pt-2 border-t border-slate-800/80">
                      {card.highlights.map((h) => (
                        <li key={h} className="flex items-start gap-2 text-xs text-slate-300">
                          <span className="text-sky-400 mt-0.5">•</span>
                          <span>{h}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <button
                    disabled={!isEnabled || selecting !== null}
                    onClick={() => handleSelect(card.key)}
                    className={`mt-6 w-full py-2.5 px-4 rounded-xl text-sm font-semibold transition-all ${
                      isEnabled
                        ? "bg-sky-500 hover:bg-sky-400 text-slate-950 shadow-lg shadow-sky-500/15 disabled:opacity-60"
                        : "bg-slate-800 text-slate-500 cursor-not-allowed"
                    }`}
                  >
                    {!isEnabled
                      ? "Disabled by Admin"
                      : selecting === card.key
                      ? "Loading Workspace..."
                      : `Select ${card.title.split(" ")[0]} Market`}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
