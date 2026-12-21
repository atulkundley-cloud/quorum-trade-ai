"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
}

const INDICES = [
  { key: "NIFTY", label: "NIFTY 50", exchange: "NSE", lotSize: 25 },
  { key: "BANKNIFTY", label: "BANK NIFTY", exchange: "NSE", lotSize: 15 },
  { key: "SENSEX", label: "SENSEX", exchange: "BSE", lotSize: 10 },
  { key: "FINNIFTY", label: "FINNIFTY", exchange: "NSE", lotSize: 25 },
];

const TIMEFRAMES = ["1m", "3m", "5m", "15m", "30m", "1h", "1d"];
const STYLES = ["SCALPING", "INTRADAY", "POSITIONAL"] as const;

function SimpleCandles({ candles }: { candles: Candle[] }) {
  if (!candles || candles.length === 0) {
    return (
      <div className="h-64 flex items-center justify-center text-xs text-slate-500 border border-slate-800/80 rounded-xl bg-[#080e1a]">
        No candle data available for this timeframe.
      </div>
    );
  }
  const slice = candles.slice(-60);
  const minLow = Math.min(...slice.map((c) => c.low));
  const maxHigh = Math.max(...slice.map((c) => c.high));
  const range = Math.max(maxHigh - minLow, 0.01);
  const w = 720;
  const h = 240;
  const pad = 16;
  const colW = (w - pad * 2) / slice.length;

  return (
    <div className="w-full overflow-hidden rounded-xl border border-slate-800/80 bg-[#080e1a] p-2">
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full h-56 sm:h-64">
        {slice.map((c, idx) => {
          const x = pad + idx * colW + colW / 2;
          const yHigh = pad + ((maxHigh - c.high) / range) * (h - pad * 2);
          const yLow = pad + ((maxHigh - c.low) / range) * (h - pad * 2);
          const yOpen = pad + ((maxHigh - c.open) / range) * (h - pad * 2);
          const yClose = pad + ((maxHigh - c.close) / range) * (h - pad * 2);
          const bull = c.close >= c.open;
          const color = bull ? "#34d399" : "#fb7185";
          const bodyTop = Math.min(yOpen, yClose);
          const bodyH = Math.max(1.5, Math.abs(yClose - yOpen));
          const bw = Math.max(2, colW * 0.6);
          return (
            <g key={`${c.time}-${idx}`}>
              <line x1={x} y1={yHigh} x2={x} y2={yLow} stroke={color} strokeWidth={1.2} />
              <rect x={x - bw / 2} y={bodyTop} width={bw} height={bodyH} fill={color} rx={1} />
            </g>
          );
        })}
      </svg>
    </div>
  );
}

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
  const [paperBusy, setPaperBusy] = useState(false);
  const [lots, setLots] = useState(1);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [ov, ch, oc, pos] = await Promise.all([
        apiFetch("/api/markets/indian/overview"),
        apiFetch(`/api/markets/indian/chart/${selectedIndex}?interval=${timeframe}&limit=100`),
        apiFetch(
          `/api/markets/indian/option-chain/${selectedIndex}${
            selectedExpiry ? `?expiry=${encodeURIComponent(selectedExpiry)}` : ""
          }`
        ),
        apiFetch("/api/positions?status=OPEN&market_type=INDIAN"),
      ]);
      setOverview(ov);
      setChartData(ch);
      setOptionChain(oc);
      if (!selectedExpiry && oc?.selected_expiry) {
        setSelectedExpiry(oc.selected_expiry);
      }
      setPositions(Array.isArray(pos) ? pos : []);
    } catch {
      // handled gracefully
    }
  }, [selectedIndex, timeframe, selectedExpiry]);

  useEffect(() => {
    loadAll();
    const t = setInterval(loadAll, 20000);
    return () => clearInterval(t);
  }, [loadAll]);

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

  const handleExecutePaper = async (optionType: "CE" | "PE", strike: number, entryPrice: number, sl?: number, tp?: number) => {
    setPaperBusy(true);
    setStatusMsg(null);
    try {
      const meta = INDICES.find((i) => i.key === selectedIndex) || INDICES[0];
      const sym = `${selectedIndex} ${strike} ${optionType}`;
      await apiFetch("/api/markets/indian/paper/order", {
        method: "POST",
        body: JSON.stringify({
          index_key: selectedIndex,
          symbol: sym,
          option_type: optionType,
          strike,
          expiry: selectedExpiry || optionChain?.selected_expiry || "",
          side: "BUY",
          lots,
          lot_size: meta.lotSize,
          entry_price: entryPrice,
          stop_loss: sl ?? Number((entryPrice * 0.85).toFixed(2)),
          take_profit: tp ?? Number((entryPrice * 1.25).toFixed(2)),
        }),
      });
      setStatusMsg(`Paper order filled: ${sym} (${lots} lot${lots > 1 ? "s" : ""})`);
      await loadAll();
    } catch (err: any) {
      setStatusMsg(err?.message || "Paper order failed.");
    } finally {
      setPaperBusy(false);
    }
  };

  const handleClosePosition = async (pos: any) => {
    setPaperBusy(true);
    try {
      await apiFetch(`/api/markets/indian/paper/close/${pos.id}?exit_price=${pos.current_price || pos.entry_price}`, {
        method: "POST",
      });
      setStatusMsg(`Closed ${pos.symbol}`);
      await loadAll();
    } catch (err: any) {
      setStatusMsg(err?.message || "Failed to close position.");
    } finally {
      setPaperBusy(false);
    }
  };

  const paperAcc = summary?.market_paper_account;
  const tech = chartData?.technicals || {};
  const ocRows: any[] = optionChain?.rows || [];
  const atm = optionChain?.atm_strike || 0;
  const visibleRows =
    strikeFilter === "NEAR_ATM" && atm > 0
      ? ocRows.filter((r) => Math.abs(r.strike - atm) <= (selectedIndex === "NIFTY" ? 300 : 800))
      : ocRows;

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 rounded-2xl border border-[#1d2e45] bg-[#0b1322] p-5">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold text-amber-300">
            <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/30">INDIAN MARKET</span>
            <span className="text-slate-400">
              Session:{" "}
              <b className={overview?.session?.is_open ? "text-emerald-400" : "text-amber-300"}>
                {overview?.session?.status_label || "CHECKING"}
              </b>
            </span>
            {overview?.india_vix && (
              <span className="text-slate-400">
                India VIX: <b className="text-white">{overview.india_vix}</b>
              </span>
            )}
          </div>
          <h1 className="text-xl sm:text-2xl font-bold text-white mt-1">
            NSE / BSE Index &amp; Option Chain Intelligence
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="rounded-xl border border-slate-800 bg-[#080f1c] px-4 py-2 text-right">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Indian Paper Capital</div>
            <div className="text-base font-bold text-emerald-400">
              ₹{(paperAcc?.balance ?? 100000).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
            </div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#080f1c] px-4 py-2 text-right">
            <div className="text-[10px] uppercase tracking-wider text-slate-400">Realised P&amp;L</div>
            <div
              className={`text-base font-bold ${
                (paperAcc?.realised_pnl ?? 0) >= 0 ? "text-emerald-400" : "text-rose-400"
              }`}
            >
              {(paperAcc?.realised_pnl ?? 0) >= 0 ? "+" : ""}₹
              {(paperAcc?.realised_pnl ?? 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
            </div>
          </div>
        </div>
      </div>

      {statusMsg && (
        <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-200">
          {statusMsg}
        </div>
      )}

      {/* Index Spot Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {INDICES.map((idx) => {
          const item = (overview?.indices || []).find((x: any) => x.index_key === idx.key || x.key === idx.key);
          const active = selectedIndex === idx.key;
          const chg = item?.change_pct ?? 0;
          return (
            <button
              key={idx.key}
              onClick={() => {
                setSelectedIndex(idx.key);
                setSelectedExpiry("");
              }}
              className={`text-left rounded-xl border p-4 transition-all ${
                active
                  ? "border-amber-400/60 bg-[#121d31] shadow-[0_0_20px_rgba(251,191,36,0.08)]"
                  : "border-slate-800 bg-[#0b1322] hover:border-slate-700"
              }`}
            >
              <div className="flex items-center justify-between text-[11px] text-slate-400">
                <span className="font-semibold text-white">{idx.label}</span>
                <span>{idx.exchange}</span>
              </div>
              <div className="mt-2 flex items-baseline justify-between gap-2">
                <span className="text-lg font-bold text-white">
                  {item?.price ? item.price.toLocaleString("en-IN") : "—"}
                </span>
                <span className={`text-xs font-semibold ${chg >= 0 ? "text-emerald-400" : "text-rose-400"}`}>
                  {chg >= 0 ? "+" : ""}
                  {chg.toFixed(2)}%
                </span>
              </div>
              <div className="mt-1 text-[10px] text-slate-500">
                {item?.status || item?.data_status || "UNAVAILABLE"} • Lot: {idx.lotSize}
              </div>
            </button>
          );
        })}
      </div>

      {/* Chart + AI Recommendation Split */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-5">
        <div className="xl:col-span-2 rounded-2xl border border-slate-800 bg-[#0b1322] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-white">
                {selectedIndex} Spot Chart ({timeframe})
              </h2>
              <p className="text-[11px] text-slate-400">
                Status: {chartData?.data_status || "LOADING"} • Price:{" "}
                {chartData?.price ? `₹${chartData.price.toLocaleString("en-IN")}` : "—"}
              </p>
            </div>
            <div className="flex flex-wrap gap-1">
              {TIMEFRAMES.map((tf) => (
                <button
                  key={tf}
                  onClick={() => setTimeframe(tf)}
                  className={`px-2.5 py-1 rounded-md text-xs font-medium ${
                    timeframe === tf ? "bg-amber-500 text-slate-950 font-semibold" : "bg-slate-900 text-slate-400 hover:text-white"
                  }`}
                >
                  {tf}
                </button>
              ))}
            </div>
          </div>

          <SimpleCandles candles={chartData?.candles || []} />

          {/* Technical Indicators Grid */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 pt-2">
            {[
              { label: "EMA 9 / 20", val: `${tech.ema_9 ?? "—"} / ${tech.ema_20 ?? "—"}` },
              { label: "EMA 50 / 200", val: `${tech.ema_50 ?? "—"} / ${tech.ema_200 ?? "—"}` },
              { label: "RSI (14)", val: tech.rsi_14 ?? "—" },
              { label: "MACD / Hist", val: `${tech.macd_line ?? "—"} / ${tech.macd_hist ?? "—"}` },
              { label: "VWAP", val: tech.vwap ?? "—" },
              { label: "ATR (14)", val: tech.atr_14 ?? "—" },
              { label: "CPR Pivot", val: tech.cpr?.pivot ?? "—" },
              { label: "PDH / PDL", val: `${tech.pdh ?? "—"} / ${tech.pdl ?? "—"}` },
            ].map((t) => (
              <div key={t.label} className="rounded-lg border border-slate-800/80 bg-[#080f1c] px-3 py-2">
                <div className="text-[10px] text-slate-500">{t.label}</div>
                <div className="text-xs font-mono font-semibold text-slate-200 mt-0.5">{t.val}</div>
              </div>
            ))}
          </div>
        </div>

        {/* AI Option Recommendation Card */}
        <div className="rounded-2xl border border-slate-800 bg-[#0b1322] p-5 flex flex-col justify-between space-y-4">
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white">Indian AI Signal Engine</h2>
              <span className="text-[10px] px-2 py-0.5 rounded bg-sky-500/15 text-sky-300 border border-sky-500/30">
                QUANT + AI
              </span>
            </div>

            <div>
              <label className="block text-[11px] text-slate-400 mb-1.5">Trading Style</label>
              <div className="grid grid-cols-3 gap-1.5">
                {STYLES.map((s) => (
                  <button
                    key={s}
                    onClick={() => setStyle(s)}
                    className={`py-1.5 rounded-lg text-[11px] font-semibold border ${
                      style === s
                        ? "bg-sky-500/20 border-sky-400 text-sky-200"
                        : "bg-slate-900 border-slate-800 text-slate-400"
                    }`}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>

            <button
              disabled={analyzing}
              onClick={handleAnalyze}
              className="w-full py-2.5 rounded-xl bg-gradient-to-r from-amber-500 to-orange-500 text-slate-950 font-bold text-xs shadow-lg shadow-amber-500/15 disabled:opacity-60"
            >
              {analyzing ? "Analyzing Index & Option Chain..." : `Generate ${selectedIndex} Signal`}
            </button>

            {aiSignal ? (
              <div className="rounded-xl border border-slate-800 bg-[#080f1c] p-4 space-y-2.5 text-xs">
                <div className="flex items-center justify-between">
                  <span
                    className={`px-2.5 py-1 rounded-md font-bold ${
                      aiSignal.decision === "BUY CE"
                        ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                        : aiSignal.decision === "BUY PE"
                        ? "bg-rose-500/20 text-rose-300 border border-rose-500/40"
                        : "bg-slate-800 text-slate-300"
                    }`}
                  >
                    {aiSignal.decision}
                  </span>
                  <span className="text-slate-400">
                    Confidence: <b className="text-white">{aiSignal.confidence}%</b>
                  </span>
                </div>

                {aiSignal.strike_price && (
                  <div className="text-slate-300 font-mono">
                    Strike: <b>{aiSignal.strike_price} {aiSignal.option_type}</b> ({aiSignal.expiry || "Weekly"})
                  </div>
                )}

                <div className="grid grid-cols-3 gap-2 pt-1 text-[11px]">
                  <div>
                    <div className="text-slate-500">Entry</div>
                    <div className="font-semibold text-white">{aiSignal.entry_price ?? "—"}</div>
                  </div>
                  <div>
                    <div className="text-slate-500">Stop Loss</div>
                    <div className="font-semibold text-rose-400">{aiSignal.stop_loss ?? "—"}</div>
                  </div>
                  <div>
                    <div className="text-slate-500">Target 1</div>
                    <div className="font-semibold text-emerald-400">{aiSignal.target_1 ?? "—"}</div>
                  </div>
                </div>

                <p className="text-[11px] text-slate-400 leading-relaxed border-t border-slate-800 pt-2">
                  {aiSignal.technical_explanation}
                </p>
                {aiSignal.option_chain_explanation && (
                  <p className="text-[11px] text-slate-400 leading-relaxed">
                    {aiSignal.option_chain_explanation}
                  </p>
                )}

                {(aiSignal.decision === "BUY CE" || aiSignal.decision === "BUY PE") && aiSignal.strike_price && (
                  <div className="pt-2 flex items-center gap-2">
                    <input
                      type="number"
                      min={1}
                      max={20}
                      value={lots}
                      onChange={(e) => setLots(Math.max(1, Number(e.target.value) || 1))}
                      className="w-16 rounded-lg bg-slate-900 border border-slate-700 px-2 py-1.5 text-xs text-white"
                    />
                    <button
                      disabled={paperBusy}
                      onClick={() =>
                        handleExecutePaper(
                          aiSignal.option_type,
                          aiSignal.strike_price,
                          aiSignal.entry_price || 100,
                          aiSignal.stop_loss,
                          aiSignal.target_1
                        )
                      }
                      className="flex-1 py-1.5 px-3 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-xs"
                    >
                      Paper Buy ({lots} Lot)
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-slate-800 p-4 text-xs text-slate-500 text-center">
                Select a trading style and click Generate Signal to run quantitative + option chain analysis.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Advanced Option Chain */}
      <div className="rounded-2xl border border-slate-800 bg-[#0b1322] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-white">{selectedIndex} Option Chain</h2>
            <div className="flex flex-wrap gap-3 text-[11px] text-slate-400 mt-1">
              <span>Status: <b className="text-white">{optionChain?.status || optionChain?.data_status || "LOADING"}</b></span>
              <span>PCR: <b className="text-sky-300">{optionChain?.pcr ?? "—"}</b></span>
              <span>Max Pain: <b className="text-amber-300">{optionChain?.max_pain ?? "—"}</b></span>
              <span>ATM: <b className="text-white">{optionChain?.atm_strike ?? "—"}</b></span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {Array.isArray(optionChain?.expiries) && optionChain.expiries.length > 0 && (
              <select
                value={selectedExpiry}
                onChange={(e) => setSelectedExpiry(e.target.value)}
                className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-xs text-white"
              >
                {optionChain.expiries.map((exp: string) => (
                  <option key={exp} value={exp}>
                    {exp}
                  </option>
                ))}
              </select>
            )}
            <button
              onClick={() => setStrikeFilter((f) => (f === "NEAR_ATM" ? "ALL" : "NEAR_ATM"))}
              className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-300"
            >
              {strikeFilter === "NEAR_ATM" ? "Showing Near ATM" : "Showing All Strikes"}
            </button>
          </div>
        </div>

        {(optionChain?.status === "DATA UNAVAILABLE" || optionChain?.data_status === "DATA UNAVAILABLE" || visibleRows.length === 0) ? (
          <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-5 text-xs text-amber-200">
            <b>DATA UNAVAILABLE:</b> {optionChain?.message || "Live NSE Option Chain feed is currently unreachable. Connect an authorized NSE/broker data provider or retry during market hours. No fabricated option prices are displayed."}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[11px] text-right border-collapse">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 px-2">CE OI</th>
                  <th className="py-2 px-2">CE IV</th>
                  <th className="py-2 px-2">CE Delta</th>
                  <th className="py-2 px-2">CE LTP</th>
                  <th className="py-2 px-3 text-center bg-slate-900/80 text-white">STRIKE</th>
                  <th className="py-2 px-2">PE LTP</th>
                  <th className="py-2 px-2">PE Delta</th>
                  <th className="py-2 px-2">PE IV</th>
                  <th className="py-2 px-2">PE OI</th>
                </tr>
              </thead>
              <tbody>
                {visibleRows.slice(0, 21).map((r: any) => {
                  const isAtm = r.strike === atm;
                  const ceOi = r.ce?.oi ?? r.ce_oi ?? 0;
                  const ceIv = r.ce?.iv ?? r.ce_iv ?? 0;
                  const ceDelta = r.ce?.greeks?.delta ?? r.ce_greeks?.delta ?? "—";
                  const ceLtp = r.ce?.ltp ?? r.ce_ltp ?? 0;
                  const peLtp = r.pe?.ltp ?? r.pe_ltp ?? 0;
                  const peDelta = r.pe?.greeks?.delta ?? r.pe_greeks?.delta ?? "—";
                  const peIv = r.pe?.iv ?? r.pe_iv ?? 0;
                  const peOi = r.pe?.oi ?? r.pe_oi ?? 0;
                  return (
                    <tr
                      key={r.strike}
                      className={`border-b border-slate-800/50 hover:bg-slate-900/50 ${
                        isAtm ? "bg-amber-500/10" : ""
                      }`}
                    >
                      <td className="py-2 px-2 text-slate-300">{Number(ceOi).toLocaleString("en-IN")}</td>
                      <td className="py-2 px-2 text-slate-400">{ceIv}%</td>
                      <td className="py-2 px-2 text-slate-400">{ceDelta}</td>
                      <td className="py-2 px-2">
                        <button
                          disabled={paperBusy || !ceLtp}
                          onClick={() => handleExecutePaper("CE", r.strike, ceLtp)}
                          className="font-semibold text-emerald-400 hover:underline"
                          title="Paper Buy CE"
                        >
                          {ceLtp || "—"}
                        </button>
                      </td>
                      <td className="py-2 px-3 text-center font-bold text-white bg-slate-900/70">
                        {r.strike} {isAtm ? "• ATM" : ""}
                      </td>
                      <td className="py-2 px-2">
                        <button
                          disabled={paperBusy || !peLtp}
                          onClick={() => handleExecutePaper("PE", r.strike, peLtp)}
                          className="font-semibold text-rose-400 hover:underline"
                          title="Paper Buy PE"
                        >
                          {peLtp || "—"}
                        </button>
                      </td>
                      <td className="py-2 px-2 text-slate-400">{peDelta}</td>
                      <td className="py-2 px-2 text-slate-400">{peIv}%</td>
                      <td className="py-2 px-2 text-slate-300">{Number(peOi).toLocaleString("en-IN")}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Isolated Indian Open Paper Positions */}
      <div className="rounded-2xl border border-slate-800 bg-[#0b1322] p-5 space-y-3">
        <h2 className="text-sm font-semibold text-white">Indian Market Open Paper Positions ({positions.length})</h2>
        {positions.length === 0 ? (
          <div className="text-xs text-slate-500">No open Indian paper positions.</div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {positions.map((pos) => (
              <div key={pos.id} className="rounded-xl border border-slate-800 bg-[#080f1c] p-4 flex items-center justify-between gap-3">
                <div>
                  <div className="text-xs font-bold text-white">{pos.symbol}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    Qty: {pos.quantity} • Entry: ₹{pos.entry_price} • SL: ₹{pos.stop_loss_price ?? "—"} • TP: ₹{pos.take_profit_price ?? "—"}
                  </div>
                </div>
                <button
                  disabled={paperBusy}
                  onClick={() => handleClosePosition(pos)}
                  className="px-3 py-1.5 rounded-lg bg-rose-500/20 border border-rose-500/40 text-rose-300 text-xs font-semibold hover:bg-rose-500/30"
                >
                  Exit Paper
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
