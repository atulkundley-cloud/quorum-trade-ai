"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import CleanMarketChart from "@/components/CleanMarketChart";
import MarketAIChatBox from "@/components/MarketAIChatBox";

const INDICES = [
  { key: "NIFTY", label: "NIFTY 50", exchange: "NSE", lotSize: 75 },
  { key: "BANKNIFTY", label: "BANK NIFTY", exchange: "NSE", lotSize: 30 },
  { key: "SENSEX", label: "SENSEX", exchange: "BSE", lotSize: 20 },
  { key: "FINNIFTY", label: "FINNIFTY", exchange: "NSE", lotSize: 65 },
];

const TIMEFRAMES = ["1m", "3m", "5m", "15m", "30m", "1h", "1d"];
const STYLES = ["SCALPING", "INTRADAY", "POSITIONAL"] as const;

export default function IndianMarketDashboard({ summary }: { summary: any }) {
  const [selectedIndex, setSelectedIndex] = useState("NIFTY");
  const [timeframe, setTimeframe] = useState("5m");
  const [style, setStyle] = useState<(typeof STYLES)[number]>("SCALPING");
  const [overview, setOverview] = useState<any>(null);
  const [chartData, setChartData] = useState<any>(null);
  const [optionChain, setOptionChain] = useState<any>(null);
  const [selectedExpiry, setSelectedExpiry] = useState<string>("");
  const [strikeFilter, setStrikeFilter] = useState<"ALL" | "NEAR_ATM">("NEAR_ATM");
  const [aiSignal, setAiSignal] = useState<any>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [positions, setPositions] = useState<any[]>([]);
  const [paperBalance, setPaperBalance] = useState<number>(summary?.market_paper_account?.balance ?? 100000);
  const [realisedPnl, setRealisedPnl] = useState<number>(summary?.market_paper_account?.realised_pnl ?? 0);
  const [paperBusy, setPaperBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<string>("");

  // Demo Options Order Ticket state
  const [ticketSide, setTicketSide] = useState<"BUY" | "SELL">("BUY");
  const [ticketOptType, setTicketOptType] = useState<"CE" | "PE">("CE");
  const [ticketStrike, setTicketStrike] = useState<number>(0);
  const [ticketPrice, setTicketPrice] = useState<number>(100);
  const [ticketLots, setTicketLots] = useState<number>(1);
  const [ticketSl, setTicketSl] = useState<string>("");
  const [ticketTp, setTicketTp] = useState<string>("");

  const activeMeta = INDICES.find((i) => i.key === selectedIndex) || INDICES[0];

  const loadFast = useCallback(async () => {
    if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
    try {
      const [ov, pos, mktState] = await Promise.all([
        apiFetch("/api/markets/indian/overview"),
        apiFetch("/api/positions?status=OPEN&market_type=INDIAN"),
        apiFetch("/api/markets/state").catch(() => null),
      ]);
      setOverview(ov);
      setPositions(Array.isArray(pos) ? pos : []);
      if (mktState?.paper_accounts?.INDIAN) {
        setPaperBalance(mktState.paper_accounts.INDIAN.balance);
        setRealisedPnl(mktState.paper_accounts.INDIAN.realised_pnl);
      }
      setLastUpdated(
        new Date().toLocaleTimeString("en-IN", {
          timeZone: "Asia/Kolkata",
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
          hour12: false,
        })
      );
    } catch {
      // handled gracefully
    }
  }, []);

  const loadDeep = useCallback(async () => {
    if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
    try {
      const [ch, oc] = await Promise.all([
        apiFetch(`/api/markets/indian/chart/${selectedIndex}?interval=${timeframe}&limit=240`),
        apiFetch(
          `/api/markets/indian/option-chain/${selectedIndex}${
            selectedExpiry ? `?expiry=${encodeURIComponent(selectedExpiry)}` : ""
          }`
        ),
      ]);
      setChartData(ch);
      setOptionChain(oc);
      if (!selectedExpiry && oc?.selected_expiry) {
        setSelectedExpiry(oc.selected_expiry);
      }
      // Pre-fill ATM strike & live LTP in ticket if not manually chosen yet
      if (oc?.atm_strike && (!ticketStrike || ticketStrike === 0)) {
        const atmRow = (oc.rows || []).find((r: any) => Number(r.strike) === Number(oc.atm_strike));
        setTicketStrike(Number(oc.atm_strike));
        if (atmRow) {
          const px = ticketOptType === "CE" ? atmRow.ce_ltp ?? atmRow.ce?.ltp : atmRow.pe_ltp ?? atmRow.pe?.ltp;
          if (px && px > 0) setTicketPrice(Number(px));
        }
      }
    } catch {
      // handled gracefully
    }
  }, [selectedIndex, timeframe, selectedExpiry, ticketStrike, ticketOptType]);

  // Initial load + fast 3s quote/P&L refresh + 12s chart/option-chain refresh
  useEffect(() => {
    loadFast();
    loadDeep();
    const fastTimer = setInterval(loadFast, 3000);
    const deepTimer = setInterval(loadDeep, 12000);
    return () => {
      clearInterval(fastTimer);
      clearInterval(deepTimer);
    };
  }, [loadFast, loadDeep]);

  const handleAnalyze = async () => {
    setAnalyzing(true);
    setStatusMsg(null);
    try {
      const res = await apiFetch("/api/markets/indian/analyze", {
        method: "POST",
        body: JSON.stringify({ index_key: selectedIndex, timeframe, style }),
      });
      setAiSignal(res);
    } catch (err: any) {
      setStatusMsg(err?.message || "Failed to generate Indian market signal.");
    } finally {
      setAnalyzing(false);
    }
  };

  const handlePlacePaperOrder = async (opts?: {
    side?: "BUY" | "SELL";
    optType?: "CE" | "PE";
    strike?: number;
    price?: number;
    sl?: number;
    tp?: number;
  }) => {
    const side = opts?.side || ticketSide;
    const optType = opts?.optType || ticketOptType;
    const strike = opts?.strike ?? (ticketStrike || optionChain?.atm_strike || 0);
    const price = opts?.price ?? ticketPrice;
    if (!strike || price <= 0) {
      setStatusMsg("Please select a valid strike and positive option premium.");
      return;
    }
    setPaperBusy(true);
    setStatusMsg(null);
    try {
      const sym = `${selectedIndex} ${strike} ${optType}`;
      const res = await apiFetch("/api/markets/indian/paper/order", {
        method: "POST",
        body: JSON.stringify({
          index_key: selectedIndex,
          symbol: sym,
          option_type: optType,
          strike,
          expiry: selectedExpiry || optionChain?.selected_expiry || "",
          side,
          lots: ticketLots,
          lot_size: activeMeta.lotSize,
          entry_price: Number(price),
          stop_loss: opts?.sl ?? (ticketSl ? Number(ticketSl) : null),
          take_profit: opts?.tp ?? (ticketTp ? Number(ticketTp) : null),
        }),
      });
      setStatusMsg(`Demo ${side} filled: ${sym} × ${ticketLots} lot(s) @ ₹${price} | Remaining ₹${Number(res.remaining_balance_inr).toLocaleString("en-IN")}`);
      await loadFast();
    } catch (err: any) {
      setStatusMsg(err?.message || "Demo order failed.");
    } finally {
      setPaperBusy(false);
    }
  };

  const handleAddFunds = async (amount: number, action: "ADD" | "RESET" = "ADD") => {
    setPaperBusy(true);
    setStatusMsg(null);
    try {
      const res = await apiFetch("/api/markets/indian/paper/fund", {
        method: "POST",
        body: JSON.stringify({ amount_inr: amount, action }),
      });
      setPaperBalance(res.balance_inr);
      setStatusMsg(
        action === "RESET"
          ? `Demo wallet reset to ₹${Number(res.balance_inr).toLocaleString("en-IN")}`
          : `Added ₹${amount.toLocaleString("en-IN")} to Demo wallet!`
      );
    } catch (err: any) {
      setStatusMsg(err?.message || "Could not update demo funds.");
    } finally {
      setPaperBusy(false);
    }
  };

  // Match live LTP from Option Chain for real-time unrealized P&L
  const getLivePremiumForPosition = (pos: any): number => {
    const parts = String(pos.symbol || "").split(" ");
    const strike = Number(parts[1]);
    const opt = parts[2]?.toUpperCase();
    if (strike && optionChain?.rows?.length) {
      const row = optionChain.rows.find((r: any) => Number(r.strike) === strike);
      if (row) {
        const px = opt === "CE" ? Number(row.ce_ltp ?? row.ce?.ltp ?? 0) : Number(row.pe_ltp ?? row.pe?.ltp ?? 0);
        if (px > 0) return px;
      }
    }
    return Number(pos.current_price || pos.entry_price || 0);
  };

  const totalUnrealisedPnl = positions.reduce((acc, p) => {
    const ltp = getLivePremiumForPosition(p);
    const isShort = String(p.side || "").toUpperCase().startsWith("SELL");
    const pnl = isShort ? (p.entry_price - ltp) * p.quantity : (ltp - p.entry_price) * p.quantity;
    return acc + pnl;
  }, 0);

  const handleClosePosition = async (pos: any) => {
    const exitPx = getLivePremiumForPosition(pos);
    setPaperBusy(true);
    setStatusMsg(null);
    try {
      const res = await apiFetch(`/api/markets/indian/paper/close/${pos.id}?exit_price=${exitPx}`, {
        method: "POST",
      });
      setStatusMsg(`Closed ${pos.symbol} @ ₹${exitPx.toFixed(2)} | Net P&L: ₹${Number(res.net_pnl_inr).toLocaleString("en-IN")}`);
      await loadFast();
    } catch (err: any) {
      setStatusMsg(err?.message || "Failed to close position.");
    } finally {
      setPaperBusy(false);
    }
  };

  const loadStrikeIntoTicket = (strike: number, optType: "CE" | "PE", side: "BUY" | "SELL", ltp: number) => {
    setTicketStrike(strike);
    setTicketOptType(optType);
    setTicketSide(side);
    if (ltp > 0) setTicketPrice(ltp);
    setStatusMsg(`Loaded ${selectedIndex} ${strike} ${optType} (${side}) @ ₹${ltp} into Order Ticket.`);
  };

  const tech = chartData?.technicals || {};
  const ocRows: any[] = optionChain?.rows || [];
  const atm = Number(optionChain?.atm_strike || 0);
  const visibleRows =
    strikeFilter === "NEAR_ATM" && atm > 0
      ? ocRows.filter((r) => Math.abs(Number(r.strike) - atm) <= (selectedIndex === "NIFTY" ? 300 : 800))
      : ocRows;

  const estQty = ticketLots * activeMeta.lotSize;
  const estNotional = estQty * ticketPrice;
  const estCharges = 20 + estNotional * 0.0005;
  const estRequired = ticketSide === "BUY" ? estNotional + estCharges : Math.max(25000, estNotional * 3.5) + estCharges;

  return (
    <div className="space-y-5 text-slate-900">
      {/* Clean Header & Demo Wallet Bar */}
      <div className="rounded-2xl border border-slate-200 bg-white shadow-sm p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="px-2.5 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-800 font-semibold">
              INDIAN MARKET · NSE / BSE
            </span>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 font-medium">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              Auto-Live {lastUpdated ? `· ${lastUpdated} IST` : ""}
            </span>
            <span className="text-slate-500">
              Session:{" "}
              <b className={overview?.session?.is_open ? "text-emerald-700" : "text-amber-700"}>
                {overview?.session?.status_label || "CHECKING"}
              </b>
            </span>
            {overview?.india_vix && (
              <span className="text-slate-500">
                India VIX: <b className="text-slate-900">{overview.india_vix}</b>
              </span>
            )}
          </div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 mt-1.5">
            Index Options Live Terminal &amp; AI Assistant
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-right">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Demo Cash</div>
            <div className="text-base font-bold text-slate-900 tabular-nums">
              ₹{paperBalance.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-right">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Live P&amp;L</div>
            <div className={`text-base font-bold tabular-nums ${totalUnrealisedPnl >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
              {totalUnrealisedPnl >= 0 ? "+" : ""}₹{totalUnrealisedPnl.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2 text-right">
            <div className="text-[10px] uppercase tracking-wider text-slate-500">Realised P&amp;L</div>
            <div className={`text-base font-bold tabular-nums ${realisedPnl >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
              {realisedPnl >= 0 ? "+" : ""}₹{realisedPnl.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
            </div>
          </div>
          <div className="flex flex-col gap-1">
            <button
              type="button"
              disabled={paperBusy}
              onClick={() => handleAddFunds(50000, "ADD")}
              className="px-2.5 py-1 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-[10px] font-semibold"
            >
              + ₹50k Demo
            </button>
            <button
              type="button"
              disabled={paperBusy}
              onClick={() => handleAddFunds(100000, "RESET")}
              className="px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-[10px] font-semibold"
            >
              Reset ₹1L
            </button>
          </div>
        </div>
      </div>

      {statusMsg && (
        <div className="rounded-xl border border-sky-200 bg-sky-50 px-4 py-2.5 text-xs text-sky-900 font-medium">
          {statusMsg}
        </div>
      )}

      {/* Live Index Spot Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {INDICES.map((idx) => {
          const item = (overview?.indices || []).find((x: any) => x.index_key === idx.key || x.key === idx.key);
          const active = selectedIndex === idx.key;
          const chg = Number(item?.change_pct ?? 0);
          return (
            <button
              key={idx.key}
              type="button"
              onClick={() => {
                setSelectedIndex(idx.key);
                setSelectedExpiry("");
                setTicketStrike(0);
              }}
              className={`text-left rounded-2xl border p-4 transition-all ${
                active
                  ? "border-sky-500 bg-sky-50/70 shadow-sm ring-1 ring-sky-500/20"
                  : "border-slate-200 bg-white hover:border-slate-300 shadow-sm"
              }`}
            >
              <div className="flex items-center justify-between text-[11px] text-slate-500">
                <span className="font-bold text-slate-900">{idx.label}</span>
                <span className="px-1.5 py-0.5 rounded bg-slate-100 text-[10px] font-semibold">{idx.exchange}</span>
              </div>
              <div className="mt-2 flex items-baseline justify-between gap-2">
                <span className="text-lg font-bold text-slate-900 tabular-nums">
                  {item?.price ? Number(item.price).toLocaleString("en-IN") : "—"}
                </span>
                <span className={`text-xs font-bold tabular-nums ${chg >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
                  {chg >= 0 ? "▲ +" : "▼ "}
                  {Math.abs(chg).toFixed(2)}%
                </span>
              </div>
              <div className="mt-1 text-[10px] text-slate-500">
                {item?.status || "UNAVAILABLE"} • Lot: {idx.lotSize}
              </div>
            </button>
          );
        })}
      </div>

      {/* Main Split: Easy Interactive Chart + Demo CE/PE Order Ticket */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
        <div className="xl:col-span-2 rounded-2xl border border-slate-200 bg-white shadow-sm p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-bold text-slate-900">
                {activeMeta.label} Live Chart ({timeframe})
              </h2>
              <p className="text-[11px] text-slate-500">
                Current Spot: <b className="text-slate-900">{chartData?.price ? `₹${Number(chartData.price).toLocaleString("en-IN")}` : "—"}</b>
                {" • "}Hover chart par le jakar har candle ka OHLC dekhein
              </p>
            </div>
            <div className="flex flex-nowrap overflow-x-auto gap-1 pb-0.5 max-w-full">
              {TIMEFRAMES.map((tf) => (
                <button
                  key={tf}
                  type="button"
                  onClick={() => setTimeframe(tf)}
                  className={`shrink-0 px-2.5 py-1 rounded-lg text-xs font-semibold border ${
                    timeframe === tf
                      ? "bg-sky-600 text-white border-sky-600"
                      : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
                  }`}
                >
                  {tf}
                </button>
              ))}
            </div>
          </div>

          <CleanMarketChart
            candles={chartData?.candles || []}
            symbol={activeMeta.label}
            vwap={tech.vwap}
            ema9={tech.ema_9}
            ema20={tech.ema_20}
          />

          {/* Compact Key Levels & Indicators */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            {[
              { label: "EMA 9 / 20", val: `${tech.ema_9 ?? "—"} / ${tech.ema_20 ?? "—"}` },
              { label: "EMA 50 / 200", val: `${tech.ema_50 ?? "—"} / ${tech.ema_200 ?? "—"}` },
              { label: "RSI (14)", val: tech.rsi_14 ?? "—" },
              { label: "MACD Hist", val: tech.macd_hist ?? "—" },
              { label: "VWAP", val: tech.vwap ?? "—" },
              { label: "ATR (14)", val: tech.atr_14 ?? "—" },
              { label: "CPR Pivot", val: tech.cpr?.pivot ?? "—" },
              { label: "PDH / PDL", val: `${tech.pdh ?? "—"} / ${tech.pdl ?? "—"}` },
            ].map((t) => (
              <div key={t.label} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
                <div className="text-[10px] font-medium text-slate-500">{t.label}</div>
                <div className="text-xs font-mono font-bold text-slate-900 mt-0.5">{t.val}</div>
              </div>
            ))}
          </div>
        </div>

        {/* Dedicated Demo Options Order Ticket (BUY / SELL | CALL / PUT) */}
        <div className="rounded-2xl border border-slate-200 bg-white shadow-sm p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-bold text-slate-900">Demo Options Order</h2>
            <span className="px-2 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-[10px] font-semibold text-amber-800">
              NO REAL MONEY
            </span>
          </div>

          {/* BUY / SELL Toggle */}
          <div className="grid grid-cols-2 gap-1.5 bg-slate-100 p-1 rounded-xl">
            <button
              type="button"
              onClick={() => setTicketSide("BUY")}
              className={`py-2 rounded-lg text-xs font-bold transition-all ${
                ticketSide === "BUY" ? "bg-emerald-600 text-white shadow-sm" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              BUY
            </button>
            <button
              type="button"
              onClick={() => setTicketSide("SELL")}
              className={`py-2 rounded-lg text-xs font-bold transition-all ${
                ticketSide === "SELL" ? "bg-rose-600 text-white shadow-sm" : "text-slate-600 hover:text-slate-900"
              }`}
            >
              SELL
            </button>
          </div>

          {/* CALL (CE) / PUT (PE) Toggle */}
          <div className="grid grid-cols-2 gap-1.5">
            <button
              type="button"
              onClick={() => {
                setTicketOptType("CE");
                const row = ocRows.find((r) => Number(r.strike) === Number(ticketStrike));
                if (row) setTicketPrice(Number(row.ce_ltp ?? row.ce?.ltp ?? ticketPrice));
              }}
              className={`py-2 rounded-lg text-xs font-bold border ${
                ticketOptType === "CE"
                  ? "bg-emerald-50 border-emerald-500 text-emerald-800"
                  : "bg-white border-slate-200 text-slate-600"
              }`}
            >
              CALL (CE) ▲
            </button>
            <button
              type="button"
              onClick={() => {
                setTicketOptType("PE");
                const row = ocRows.find((r) => Number(r.strike) === Number(ticketStrike));
                if (row) setTicketPrice(Number(row.pe_ltp ?? row.pe?.ltp ?? ticketPrice));
              }}
              className={`py-2 rounded-lg text-xs font-bold border ${
                ticketOptType === "PE"
                  ? "bg-rose-50 border-rose-500 text-rose-800"
                  : "bg-white border-slate-200 text-slate-600"
              }`}
            >
              PUT (PE) ▼
            </button>
          </div>

          {/* Strike & Lots */}
          <div className="grid grid-cols-2 gap-2.5 text-xs">
            <div>
              <label className="block text-[10px] font-semibold text-slate-500 mb-1">Strike Price</label>
              <select
                value={ticketStrike || atm || ""}
                onChange={(e) => {
                  const s = Number(e.target.value);
                  setTicketStrike(s);
                  const row = ocRows.find((r) => Number(r.strike) === s);
                  if (row) {
                    const px = ticketOptType === "CE" ? Number(row.ce_ltp ?? row.ce?.ltp ?? 0) : Number(row.pe_ltp ?? row.pe?.ltp ?? 0);
                    if (px > 0) setTicketPrice(px);
                  }
                }}
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 font-semibold text-slate-900"
              >
                {ocRows.length > 0 ? (
                  ocRows.map((r) => (
                    <option key={r.strike} value={r.strike}>
                      {r.strike} {Number(r.strike) === atm ? "(ATM)" : ""}
                    </option>
                  ))
                ) : (
                  <option value={ticketStrike || 25500}>{ticketStrike || 25500}</option>
                )}
              </select>
            </div>
            <div>
              <label className="block text-[10px] font-semibold text-slate-500 mb-1">
                Lots ({activeMeta.lotSize}/lot)
              </label>
              <input
                type="number"
                min={1}
                max={50}
                value={ticketLots}
                onChange={(e) => setTicketLots(Math.max(1, Number(e.target.value) || 1))}
                className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 font-semibold text-slate-900"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2 text-xs">
            <div>
              <label className="block text-[10px] font-semibold text-slate-500 mb-1">Premium (₹)</label>
              <input
                type="number"
                step="0.05"
                value={ticketPrice}
                onChange={(e) => setTicketPrice(Math.max(0.05, Number(e.target.value) || 0))}
                className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 font-mono font-bold text-slate-900"
              />
            </div>
            <div>
              <label className="block text-[10px] font-semibold text-slate-500 mb-1">SL (opt)</label>
              <input
                type="number"
                step="0.05"
                placeholder="Auto"
                value={ticketSl}
                onChange={(e) => setTicketSl(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 font-mono text-slate-900"
              />
            </div>
            <div>
              <label className="block text-[10px] font-semibold text-slate-500 mb-1">Target (opt)</label>
              <input
                type="number"
                step="0.05"
                placeholder="Auto"
                value={ticketTp}
                onChange={(e) => setTicketTp(e.target.value)}
                className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 font-mono text-slate-900"
              />
            </div>
          </div>

          {/* Cost Summary */}
          <div className="rounded-xl bg-slate-50 border border-slate-200 p-3 text-[11px] space-y-1">
            <div className="flex justify-between">
              <span className="text-slate-500">Quantity</span>
              <span className="font-semibold text-slate-900">{estQty} units</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">{ticketSide === "BUY" ? "Est. Cost + Charges" : "Est. Margin Required"}</span>
              <span className="font-bold text-slate-900">₹{estRequired.toLocaleString("en-IN", { maximumFractionDigits: 2 })}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-slate-500">Est. Brokerage &amp; Taxes</span>
              <span className="text-slate-700">₹{estCharges.toFixed(2)}</span>
            </div>
          </div>

          <button
            type="button"
            disabled={paperBusy}
            onClick={() => handlePlacePaperOrder()}
            className={`w-full py-2.5 rounded-xl font-bold text-xs text-white shadow-sm disabled:opacity-60 ${
              ticketSide === "BUY" ? "bg-emerald-600 hover:bg-emerald-500" : "bg-rose-600 hover:bg-rose-500"
            }`}
          >
            {paperBusy
              ? "Executing Demo Order..."
              : `${ticketSide} ${selectedIndex} ${ticketStrike || atm} ${ticketOptType} (${ticketLots} Lot)`}
          </button>
        </div>
      </div>

      {/* Clear AI Recommendation & Market AI Chat Box Split */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        {/* Clear AI Recommendation Panel */}
        <div className="rounded-2xl border border-slate-200 bg-white shadow-sm p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold text-slate-900">AI Recommendation &amp; Setup Score</h2>
              <p className="text-[11px] text-slate-500">Quant + Option Chain + 4-AI Unanimous Check</p>
            </div>
            <div className="flex gap-1">
              {STYLES.map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setStyle(s)}
                  className={`px-2 py-1 rounded-lg text-[10px] font-semibold border ${
                    style === s ? "bg-sky-50 border-sky-400 text-sky-800" : "bg-white border-slate-200 text-slate-500"
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>

          <button
            type="button"
            disabled={analyzing}
            onClick={handleAnalyze}
            className="w-full py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-bold text-xs disabled:opacity-60"
          >
            {analyzing ? "Analyzing Multi-TF + Option Chain + 4 AIs..." : `Run Complete ${activeMeta.label} AI Analysis`}
          </button>

          {aiSignal ? (
            <div className="space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl bg-slate-50 border border-slate-200">
                <div className="flex items-center gap-2">
                  <span
                    className={`px-3 py-1 rounded-lg font-extrabold text-xs ${
                      aiSignal.decision === "BUY CE"
                        ? "bg-emerald-600 text-white"
                        : aiSignal.decision === "BUY PE"
                        ? "bg-rose-600 text-white"
                        : "bg-slate-200 text-slate-800"
                    }`}
                  >
                    {aiSignal.decision}
                  </span>
                  <span className="font-semibold text-slate-900">
                    {aiSignal.strike_price ? `${aiSignal.strike_price} ${aiSignal.option_type !== "NONE" ? aiSignal.option_type : ""}` : ""}
                  </span>
                </div>
                <div className="text-right">
                  <div className="text-[10px] text-slate-500">Setup Score</div>
                  <div className="font-bold text-slate-900">{aiSignal.setup_score ?? aiSignal.confidence ?? 0} / 100</div>
                </div>
              </div>

              {/* Score Progress Bar */}
              <div className="w-full h-2 rounded-full bg-slate-100 overflow-hidden">
                <div
                  className={`h-full rounded-full transition-all ${
                    (aiSignal.setup_score ?? aiSignal.confidence ?? 0) >= 65
                      ? "bg-emerald-500"
                      : (aiSignal.setup_score ?? aiSignal.confidence ?? 0) >= 45
                      ? "bg-amber-500"
                      : "bg-rose-500"
                  }`}
                  style={{ width: `${Math.min(100, Math.max(5, Number(aiSignal.setup_score ?? aiSignal.confidence ?? 0)))}%` }}
                />
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px]">
                <div className="rounded-lg border border-slate-200 p-2 bg-slate-50">
                  <div className="text-slate-500">Entry Range</div>
                  <div className="font-bold text-slate-900">{aiSignal.entry_range ?? "—"}</div>
                </div>
                <div className="rounded-lg border border-rose-200 p-2 bg-rose-50/60">
                  <div className="text-rose-600">Stop Loss</div>
                  <div className="font-bold text-rose-700">{aiSignal.stop_loss ?? "—"}</div>
                </div>
                <div className="rounded-lg border border-emerald-200 p-2 bg-emerald-50/60">
                  <div className="text-emerald-700">Target 1</div>
                  <div className="font-bold text-emerald-800">{aiSignal.target_1 ?? "—"}</div>
                </div>
                <div className="rounded-lg border border-emerald-200 p-2 bg-emerald-50/60">
                  <div className="text-emerald-700">Target 2</div>
                  <div className="font-bold text-emerald-800">{aiSignal.target_2 ?? "—"}</div>
                </div>
              </div>

              <div className="space-y-1.5 text-[11px] text-slate-700 bg-slate-50 border border-slate-200 rounded-xl p-3 leading-relaxed">
                <div><b>Strategy:</b> {aiSignal.strategy_name || "Quant Analysis"}</div>
                <div><b>Technical:</b> {aiSignal.technical_explanation}</div>
                <div><b>Option Chain:</b> {aiSignal.option_chain_explanation}</div>
                <div><b>Risk / Verdict:</b> {aiSignal.risk_assessment}</div>
              </div>

              {(aiSignal.decision === "BUY CE" || aiSignal.decision === "BUY PE") && (
                <button
                  type="button"
                  disabled={paperBusy}
                  onClick={() =>
                    handlePlacePaperOrder({
                      side: "BUY",
                      optType: aiSignal.option_type,
                      strike: aiSignal.strike_price,
                      price: aiSignal.option_premium || ticketPrice,
                      sl: aiSignal.stop_loss,
                      tp: aiSignal.target_1,
                    })
                  }
                  className="w-full py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-xs"
                >
                  Execute Suggested Demo Trade ({aiSignal.decision} {aiSignal.strike_price})
                </button>
              )}
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-6 text-center text-xs text-slate-500">
              Upar button click karke live technicals, Option Chain PCR/Max Pain, aur 4-AI consensus se clear recommendation paayein.
            </div>
          )}
        </div>

        {/* AI Market Chat Box */}
        <MarketAIChatBox indexKey={selectedIndex} timeframe={timeframe} />
      </div>

      {/* Live Open Demo Positions */}
      <div className="rounded-2xl border border-slate-200 bg-white shadow-sm p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-bold text-slate-900">
            Open Demo Option Positions ({positions.length})
          </h2>
          <span className={`text-xs font-bold tabular-nums ${totalUnrealisedPnl >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
            Unrealised P&amp;L: {totalUnrealisedPnl >= 0 ? "+" : ""}₹{totalUnrealisedPnl.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
          </span>
        </div>
        {positions.length === 0 ? (
          <div className="text-xs text-slate-500 py-3">
            Abhi koi open demo option position nahi hai. Order Ticket ya Option Chain se CALL/PUT BUY/SELL try karein.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {positions.map((pos) => {
              const ltp = getLivePremiumForPosition(pos);
              const isShort = String(pos.side || "").toUpperCase().startsWith("SELL");
              const pnl = isShort ? (pos.entry_price - ltp) * pos.quantity : (ltp - pos.entry_price) * pos.quantity;
              return (
                <div key={pos.id} className="rounded-xl border border-slate-200 bg-slate-50 p-4 flex items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${isShort ? "bg-rose-100 text-rose-700" : "bg-emerald-100 text-emerald-700"}`}>
                        {pos.side}
                      </span>
                      <span className="text-xs font-bold text-slate-900">{pos.symbol}</span>
                    </div>
                    <div className="text-[11px] text-slate-600 mt-1">
                      Qty: {pos.quantity} • Entry: ₹{pos.entry_price} • Live LTP: <b>₹{ltp.toFixed(2)}</b>
                    </div>
                    <div className={`text-xs font-bold mt-0.5 ${pnl >= 0 ? "text-emerald-600" : "text-rose-600"}`}>
                      P&amp;L: {pnl >= 0 ? "+" : ""}₹{pnl.toFixed(2)}
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={paperBusy}
                    onClick={() => handleClosePosition(pos)}
                    className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-semibold"
                  >
                    {isShort ? "BUY / Exit" : "SELL / Exit"}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Live NSE Option Chain */}
      <div className="rounded-2xl border border-slate-200 bg-white shadow-sm p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-slate-900">{activeMeta.label} Live Option Chain</h2>
            <div className="flex flex-wrap gap-3 text-[11px] text-slate-500 mt-1">
              <span>Status: <b className="text-emerald-700">{optionChain?.status || "LOADING"}</b></span>
              <span>PCR: <b className="text-sky-700">{optionChain?.pcr ?? "—"}</b></span>
              <span>Max Pain: <b className="text-amber-700">{optionChain?.max_pain ?? "—"}</b></span>
              <span>ATM: <b className="text-slate-900">{atm || "—"}</b></span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {Array.isArray(optionChain?.expiries) && optionChain.expiries.length > 0 && (
              <select
                value={selectedExpiry}
                onChange={(e) => setSelectedExpiry(e.target.value)}
                className="rounded-lg bg-white border border-slate-300 px-3 py-1.5 text-xs text-slate-900 font-medium"
              >
                {optionChain.expiries.map((exp: string) => (
                  <option key={exp} value={exp}>
                    {exp}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              onClick={() => setStrikeFilter((f) => (f === "NEAR_ATM" ? "ALL" : "NEAR_ATM"))}
              className="px-3 py-1.5 rounded-lg bg-slate-100 border border-slate-200 text-xs text-slate-700 font-medium"
            >
              {strikeFilter === "NEAR_ATM" ? "Near ATM" : "All Strikes"}
            </button>
          </div>
        </div>

        {optionChain?.status === "DATA UNAVAILABLE" || visibleRows.length === 0 ? (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
            <b>DATA UNAVAILABLE:</b> {optionChain?.message || "Live NSE Option Chain feed is currently unreachable. No fabricated option prices are displayed."}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[11px] text-right border-collapse">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <th className="py-2.5 px-2">CE OI</th>
                  <th className="py-2.5 px-2">CE IV</th>
                  <th className="py-2.5 px-2">Delta</th>
                  <th className="py-2.5 px-2">CE LTP (Click)</th>
                  <th className="py-2.5 px-3 text-center bg-slate-100 text-slate-900 font-bold">STRIKE</th>
                  <th className="py-2.5 px-2">PE LTP (Click)</th>
                  <th className="py-2.5 px-2">Delta</th>
                  <th className="py-2.5 px-2">PE IV</th>
                  <th className="py-2.5 px-2">PE OI</th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.slice(0, 21).map((r: any) => {
                  const isAtm = Number(r.strike) === atm;
                  const ceOi = r.ce?.oi ?? r.ce_oi ?? 0;
                  const ceIv = r.ce?.iv ?? r.ce_iv ?? 0;
                  const ceDelta = r.ce?.greeks?.delta ?? r.ce_greeks?.delta ?? "—";
                  const ceLtp = Number(r.ce?.ltp ?? r.ce_ltp ?? 0);
                  const peLtp = Number(r.pe?.ltp ?? r.pe_ltp ?? 0);
                  const peDelta = r.pe?.greeks?.delta ?? r.pe_greeks?.delta ?? "—";
                  const peIv = r.pe?.iv ?? r.pe_iv ?? 0;
                  const peOi = r.pe?.oi ?? r.pe_oi ?? 0;
                  return (
                    <tr
                      key={r.strike}
                      className={`border-b border-slate-100 hover:bg-slate-50 ${isAtm ? "bg-amber-50/60" : ""}`}
                    >
                      <td className="py-2 px-2 text-slate-600">{Number(ceOi).toLocaleString("en-IN")}</td>
                      <td className="py-2 px-2 text-slate-500">{ceIv}%</td>
                      <td className="py-2 px-2 text-slate-500">{ceDelta}</td>
                      <td className="py-2 px-2">
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => loadStrikeIntoTicket(Number(r.strike), "CE", "BUY", ceLtp)}
                            className="font-bold text-emerald-700 hover:underline"
                          >
                            ₹{ceLtp || "—"}
                          </button>
                          <button
                            type="button"
                            onClick={() => loadStrikeIntoTicket(Number(r.strike), "CE", "BUY", ceLtp)}
                            className="px-1 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[9px] font-bold"
                            title="Buy CE"
                          >
                            B
                          </button>
                          <button
                            type="button"
                            onClick={() => loadStrikeIntoTicket(Number(r.strike), "CE", "SELL", ceLtp)}
                            className="px-1 py-0.5 rounded bg-rose-100 text-rose-800 text-[9px] font-bold"
                            title="Sell CE"
                          >
                            S
                          </button>
                        </div>
                      </td>
                      <td className="py-2 px-3 text-center font-bold text-slate-900 bg-slate-100/80">
                        {r.strike} {isAtm ? "• ATM" : ""}
                      </td>
                      <td className="py-2 px-2">
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => loadStrikeIntoTicket(Number(r.strike), "PE", "BUY", peLtp)}
                            className="font-bold text-rose-700 hover:underline"
                          >
                            ₹{peLtp || "—"}
                          </button>
                          <button
                            type="button"
                            onClick={() => loadStrikeIntoTicket(Number(r.strike), "PE", "BUY", peLtp)}
                            className="px-1 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[9px] font-bold"
                            title="Buy PE"
                          >
                            B
                          </button>
                          <button
                            type="button"
                            onClick={() => loadStrikeIntoTicket(Number(r.strike), "PE", "SELL", peLtp)}
                            className="px-1 py-0.5 rounded bg-rose-100 text-rose-800 text-[9px] font-bold"
                            title="Sell PE"
                          >
                            S
                          </button>
                        </div>
                      </td>
                      <td className="py-2 px-2 text-slate-500">{peDelta}</td>
                      <td className="py-2 px-2 text-slate-500">{peIv}%</td>
                      <td className="py-2 px-2 text-slate-600">{Number(peOi).toLocaleString("en-IN")}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
