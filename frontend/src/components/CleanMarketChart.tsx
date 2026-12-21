"use client";

import React, { useMemo, useRef, useState } from "react";

export interface ChartCandle {
  open_time?: number;
  time?: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
}

interface CleanMarketChartProps {
  candles: ChartCandle[];
  symbol: string;
  vwap?: number | null;
  ema9?: number | null;
  ema20?: number | null;
  decimals?: number;
}

function calcEMA(values: number[], period: number): number[] {
  if (values.length === 0) return [];
  const k = 2 / (period + 1);
  const out: number[] = [values[0]];
  for (let i = 1; i < values.length; i++) {
    out.push(values[i] * k + out[i - 1] * (1 - k));
  }
  return out;
}

function fmtIST(ts?: number): string {
  if (!ts) return "";
  const d = new Date(ts > 1e12 ? ts : ts * 1000);
  return d.toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function fmtDateShort(ts?: number): string {
  if (!ts) return "";
  const d = new Date(ts > 1e12 ? ts : ts * 1000);
  return d.toLocaleDateString("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
  });
}

export default function CleanMarketChart({
  candles,
  symbol,
  vwap,
  decimals = 1,
}: CleanMarketChartProps) {
  const [mode, setMode] = useState<"CANDLES" | "AREA">("CANDLES");
  const [showEma, setShowEma] = useState(true);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  // Zoom & Pan state: visibleCount = how many candles shown; offsetFromEnd = 0 means latest
  const [visibleCount, setVisibleCount] = useState<number>(48);
  const [offsetFromEnd, setOffsetFromEnd] = useState<number>(0);

  const dragRef = useRef<{ active: boolean; startX: number; startOffset: number }>({
    active: false,
    startX: 0,
    startOffset: 0,
  });

  const allCandles = candles || [];
  const total = allCandles.length;
  const effVisible = Math.max(12, Math.min(visibleCount, Math.max(12, total)));
  const maxOffset = Math.max(0, total - effVisible);
  const effOffset = Math.max(0, Math.min(offsetFromEnd, maxOffset));
  const endIdx = total - effOffset;
  const startIdx = Math.max(0, endIdx - effVisible);

  const slice = useMemo(() => allCandles.slice(startIdx, endIdx), [allCandles, startIdx, endIdx]);
  const ema9All = useMemo(() => calcEMA(allCandles.map((c) => c.close), 9), [allCandles]);
  const ema20All = useMemo(() => calcEMA(allCandles.map((c) => c.close), 20), [allCandles]);
  const ema9Arr = useMemo(() => ema9All.slice(startIdx, endIdx), [ema9All, startIdx, endIdx]);
  const ema20Arr = useMemo(() => ema20All.slice(startIdx, endIdx), [ema20All, startIdx, endIdx]);

  if (total === 0 || slice.length === 0) {
    return (
      <div className="h-64 sm:h-72 flex items-center justify-center text-xs text-slate-500 border border-slate-200 rounded-xl bg-slate-50">
        No live candle data available yet for {symbol}.
      </div>
    );
  }

  const zoomIn = () => setVisibleCount((v) => Math.max(12, Math.round(v * 0.72)));
  const zoomOut = () => setVisibleCount((v) => Math.min(Math.max(24, total), Math.round(v * 1.4)));
  const panLeft = () => setOffsetFromEnd((o) => Math.min(maxOffset, o + Math.max(5, Math.round(effVisible * 0.25))));
  const panRight = () => setOffsetFromEnd((o) => Math.max(0, o - Math.max(5, Math.round(effVisible * 0.25))));
  const resetView = () => {
    setVisibleCount(48);
    setOffsetFromEnd(0);
  };

  // Responsive coordinate system: generous right margin for price pill & bottom margin for time labels
  const W = 720;
  const H = 310;
  const padL = 8;
  const padR = 76;
  const padT = 18;
  const padB = 38;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const minLow = Math.min(...slice.map((c) => c.low), vwap && effOffset === 0 ? vwap : Infinity);
  const maxHigh = Math.max(...slice.map((c) => c.high), vwap && effOffset === 0 ? vwap : -Infinity);
  const padVal = Math.max((maxHigh - minLow) * 0.1, decimals > 2 ? 0.0002 : 1);
  const yMin = minLow - padVal;
  const yMax = maxHigh + padVal;
  const yRange = Math.max(yMax - yMin, 0.00001);

  const toX = (i: number) => padL + (i + 0.5) * (plotW / slice.length);
  const toY = (v: number) => padT + ((yMax - v) / yRange) * plotH;

  const last = slice[slice.length - 1];
  const lastY = toY(last.close);
  const isUp = last.close >= slice[0].open;
  const areaLine = slice.map((c, i) => `${i === 0 ? "M" : "L"} ${toX(i).toFixed(1)} ${toY(c.close).toFixed(1)}`).join(" ");
  const areaFill = `${areaLine} L ${toX(slice.length - 1).toFixed(1)} ${(padT + plotH).toFixed(1)} L ${toX(0).toFixed(1)} ${(padT + plotH).toFixed(1)} Z`;

  const ema9Path = ema9Arr.map((v, i) => `${i === 0 ? "M" : "L"} ${toX(i).toFixed(1)} ${toY(v).toFixed(1)}`).join(" ");
  const ema20Path = ema20Arr.map((v, i) => `${i === 0 ? "M" : "L"} ${toX(i).toFixed(1)} ${toY(v).toFixed(1)}`).join(" ");

  const hovered = hoverIdx !== null && slice[hoverIdx] ? slice[hoverIdx] : null;
  const gridSteps = [0, 0.25, 0.5, 0.75, 1];
  const timeTicks = Array.from(
    new Set([0, Math.floor(slice.length * 0.33), Math.floor(slice.length * 0.66), slice.length - 1])
  );

  const handlePointerDown = (clientX: number) => {
    dragRef.current = { active: true, startX: clientX, startOffset: effOffset };
  };

  const handlePointerMove = (clientX: number, rect: DOMRect) => {
    if (dragRef.current.active) {
      const dx = clientX - dragRef.current.startX;
      const candlesPerPx = effVisible / Math.max(100, rect.width * 0.85);
      const nextOffset = Math.round(dragRef.current.startOffset + dx * candlesPerPx);
      setOffsetFromEnd(Math.max(0, Math.min(maxOffset, nextOffset)));
    }
    const relX = ((clientX - rect.left) / rect.width) * W;
    const idx = Math.floor(((relX - padL) / plotW) * slice.length);
    if (idx >= 0 && idx < slice.length) setHoverIdx(idx);
  };

  const handlePointerUp = () => {
    dragRef.current.active = false;
  };

  return (
    <div className="space-y-2.5 w-full min-w-0">
      {/* Top Toolbar: Mode + Zoom & Pan Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setMode("CANDLES")}
            className={`px-2.5 py-1.5 rounded-lg font-semibold border text-[11px] ${
              mode === "CANDLES" ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
            }`}
          >
            Candles
          </button>
          <button
            type="button"
            onClick={() => setMode("AREA")}
            className={`px-2.5 py-1.5 rounded-lg font-semibold border text-[11px] ${
              mode === "AREA" ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
            }`}
          >
            Line
          </button>
          <button
            type="button"
            onClick={() => setShowEma((v) => !v)}
            className={`px-2.5 py-1.5 rounded-lg font-semibold border text-[11px] ${
              showEma ? "bg-sky-50 text-sky-700 border-sky-200" : "bg-white text-slate-500 border-slate-200"
            }`}
          >
            EMA 9/20
          </button>
        </div>

        {/* Zoom & History Pan Controls */}
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={panLeft}
            disabled={effOffset >= maxOffset}
            title="Previous Data"
            className="w-7 h-7 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 font-bold disabled:opacity-35"
          >
            ◀
          </button>
          <button
            type="button"
            onClick={panRight}
            disabled={effOffset === 0}
            title="Latest Data"
            className="w-7 h-7 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 font-bold disabled:opacity-35"
          >
            ▶
          </button>
          <button
            type="button"
            onClick={zoomIn}
            title="Zoom In"
            className="w-7 h-7 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 font-bold text-sm"
          >
            +
          </button>
          <button
            type="button"
            onClick={zoomOut}
            title="Zoom Out"
            className="w-7 h-7 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 font-bold text-sm"
          >
            −
          </button>
          <button
            type="button"
            onClick={resetView}
            title="Reset View"
            className="px-2 h-7 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-700 text-[10px] font-semibold"
          >
            Live
          </button>
        </div>
      </div>

      {/* Hover / Latest OHLC Info Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-slate-700">
        {(() => {
          const item = hovered || last;
          return (
            <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5">
              <span className="font-semibold text-slate-900">
                {fmtDateShort(item.open_time ?? item.time)} {fmtIST(item.open_time ?? item.time) || "Latest"}
              </span>
              <span>O: <b>{item.open.toFixed(decimals)}</b></span>
              <span>H: <b className="text-emerald-700">{item.high.toFixed(decimals)}</b></span>
              <span>L: <b className="text-rose-700">{item.low.toFixed(decimals)}</b></span>
              <span>
                C:{" "}
                <b className={item.close >= item.open ? "text-emerald-700" : "text-rose-700"}>
                  {item.close.toFixed(decimals)}
                </b>
              </span>
            </div>
          );
        })()}
        <span className="text-[10px] font-sans text-slate-500">
          Showing {slice.length}/{total} bars {effOffset > 0 ? `(−${effOffset} older)` : "(Live)"}
        </span>
      </div>

      {/* Responsive Interactive SVG Chart */}
      <div
        className="w-full rounded-xl border border-slate-200 bg-white p-1.5 sm:p-2 overflow-hidden touch-pan-y cursor-grab active:cursor-grabbing"
        onWheel={(e) => {
          e.preventDefault();
          if (e.deltaY < 0) zoomIn();
          else zoomOut();
        }}
      >
        <svg
          viewBox={`0 0 ${W} ${H}`}
          preserveAspectRatio="xMidYMid meet"
          className="w-full h-auto min-h-[220px] max-h-[340px] select-none block"
          onMouseDown={(e) => handlePointerDown(e.clientX)}
          onMouseMove={(e) => handlePointerMove(e.clientX, e.currentTarget.getBoundingClientRect())}
          onMouseUp={handlePointerUp}
          onMouseLeave={() => {
            handlePointerUp();
            setHoverIdx(null);
          }}
          onTouchStart={(e) => {
            if (e.touches[0]) handlePointerDown(e.touches[0].clientX);
          }}
          onTouchMove={(e) => {
            if (e.touches[0]) handlePointerMove(e.touches[0].clientX, e.currentTarget.getBoundingClientRect());
          }}
          onTouchEnd={handlePointerUp}
        >
          <defs>
            <linearGradient id="cleanAreaGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={isUp ? "#10b981" : "#f43f5e"} stopOpacity="0.22" />
              <stop offset="100%" stopColor={isUp ? "#10b981" : "#f43f5e"} stopOpacity="0.02" />
            </linearGradient>
          </defs>

          {/* Horizontal Gridlines & Right Price Axis */}
          {gridSteps.map((s) => {
            const val = yMax - s * yRange;
            const y = padT + s * plotH;
            return (
              <g key={s}>
                <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#e2e8f0" strokeDasharray="3 3" strokeWidth={1} />
                <text x={W - padR + 6} y={y + 4} fontSize="11" fill="#475569" fontFamily="monospace">
                  {val.toFixed(decimals)}
                </text>
              </g>
            );
          })}

          {/* VWAP line */}
          {vwap && effOffset === 0 && vwap >= yMin && vwap <= yMax && (
            <line
              x1={padL}
              y1={toY(vwap)}
              x2={W - padR}
              y2={toY(vwap)}
              stroke="#7c3aed"
              strokeWidth={1.4}
              strokeDasharray="5 4"
            />
          )}

          {/* Candles or Area */}
          {mode === "AREA" ? (
            <>
              <path d={areaFill} fill="url(#cleanAreaGrad)" />
              <path d={areaLine} fill="none" stroke={isUp ? "#059669" : "#e11d48"} strokeWidth={2.4} />
            </>
          ) : (
            slice.map((c, idx) => {
              const x = toX(idx);
              const bull = c.close >= c.open;
              const col = bull ? "#10b981" : "#f43f5e";
              const bodyTop = Math.min(toY(c.open), toY(c.close));
              const bodyH = Math.max(2, Math.abs(toY(c.close) - toY(c.open)));
              const bw = Math.max(2, Math.min(12, (plotW / slice.length) * 0.65));
              return (
                <g key={idx}>
                  <line x1={x} y1={toY(c.high)} x2={x} y2={toY(c.low)} stroke={col} strokeWidth={1.3} />
                  <rect x={x - bw / 2} y={bodyTop} width={bw} height={bodyH} fill={col} rx={1} />
                </g>
              );
            })
          )}

          {/* EMA Overlays */}
          {showEma && (
            <>
              <path d={ema9Path} fill="none" stroke="#0284c7" strokeWidth={1.5} opacity={0.95} />
              <path d={ema20Path} fill="none" stroke="#d97706" strokeWidth={1.5} opacity={0.9} />
            </>
          )}

          {/* Current / Rightmost Price Line + Pill */}
          <line x1={padL} y1={lastY} x2={W - padR} y2={lastY} stroke="#0284c7" strokeWidth={1.1} strokeDasharray="4 3" />
          <rect x={W - padR + 2} y={lastY - 10} width={72} height={20} rx={4} fill="#0284c7" />
          <text
            x={W - padR + 38}
            y={lastY + 4}
            textAnchor="middle"
            fontSize="11"
            fill="#ffffff"
            fontWeight="bold"
            fontFamily="monospace"
          >
            {last.close.toFixed(decimals)}
          </text>

          {/* Hover Vertical Crosshair */}
          {hoverIdx !== null && slice[hoverIdx] && (
            <line
              x1={toX(hoverIdx)}
              y1={padT}
              x2={toX(hoverIdx)}
              y2={padT + plotH}
              stroke="#64748b"
              strokeDasharray="3 3"
              strokeWidth={1}
            />
          )}

          {/* Bottom Time + Date Labels */}
          {timeTicks.map((idx) => (
            <g key={idx}>
              <text
                x={toX(idx)}
                y={H - 16}
                textAnchor="middle"
                fontSize="10.5"
                fill="#475569"
                fontFamily="monospace"
              >
                {fmtIST(slice[idx].open_time ?? slice[idx].time)}
              </text>
              <text
                x={toX(idx)}
                y={H - 4}
                textAnchor="middle"
                fontSize="9"
                fill="#94a3b8"
                fontFamily="sans-serif"
              >
                {fmtDateShort(slice[idx].open_time ?? slice[idx].time)}
              </text>
            </g>
          ))}
        </svg>
      </div>

      {/* Compact Legend */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-500">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500" /> Up
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm bg-rose-500" /> Down
          </span>
          {showEma && (
            <>
              <span className="inline-flex items-center gap-1">
                <span className="w-3 h-0.5 bg-sky-600" /> EMA 9
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-3 h-0.5 bg-amber-600" /> EMA 20
              </span>
            </>
          )}
          {vwap && effOffset === 0 ? (
            <span className="inline-flex items-center gap-1">
              <span className="w-3 h-0.5 bg-violet-600" /> VWAP
            </span>
          ) : null}
        </div>
        <span>Drag / swipe chart left-right or use + / − to zoom history</span>
      </div>
    </div>
  );
}
