"use client";

import React, { useMemo, useState } from "react";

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

export default function CleanMarketChart({ candles, symbol, vwap }: CleanMarketChartProps) {
  const [mode, setMode] = useState<"CANDLES" | "AREA">("CANDLES");
  const [showEma, setShowEma] = useState(true);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const slice = useMemo(() => (candles || []).slice(-64), [candles]);
  const ema9Arr = useMemo(() => calcEMA(slice.map((c) => c.close), 9), [slice]);
  const ema20Arr = useMemo(() => calcEMA(slice.map((c) => c.close), 20), [slice]);

  if (slice.length === 0) {
    return (
      <div className="h-72 flex items-center justify-center text-xs text-slate-500 border border-slate-200 rounded-xl bg-slate-50">
        No live candle data available yet for {symbol}.
      </div>
    );
  }

  const W = 760;
  const H = 290;
  const padL = 12;
  const padR = 72;
  const padT = 18;
  const padB = 30;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const minLow = Math.min(...slice.map((c) => c.low), vwap ?? Infinity);
  const maxHigh = Math.max(...slice.map((c) => c.high), vwap ?? -Infinity);
  const padVal = Math.max((maxHigh - minLow) * 0.08, 1);
  const yMin = minLow - padVal;
  const yMax = maxHigh + padVal;
  const yRange = Math.max(yMax - yMin, 0.01);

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
  const timeTicks = [0, Math.floor(slice.length * 0.25), Math.floor(slice.length * 0.5), Math.floor(slice.length * 0.75), slice.length - 1];

  return (
    <div className="space-y-2.5">
      {/* Controls & Easy Legend */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setMode("CANDLES")}
            className={`px-2.5 py-1 rounded-lg font-medium border ${
              mode === "CANDLES" ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
            }`}
          >
            Candles
          </button>
          <button
            type="button"
            onClick={() => setMode("AREA")}
            className={`px-2.5 py-1 rounded-lg font-medium border ${
              mode === "AREA" ? "bg-slate-900 text-white border-slate-900" : "bg-white text-slate-600 border-slate-200 hover:bg-slate-50"
            }`}
          >
            Simple Line
          </button>
          <button
            type="button"
            onClick={() => setShowEma((v) => !v)}
            className={`px-2.5 py-1 rounded-lg font-medium border ${
              showEma ? "bg-sky-50 text-sky-700 border-sky-200" : "bg-white text-slate-500 border-slate-200"
            }`}
          >
            EMA 9/20
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-600">
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500" /> Bullish (Up)
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-sm bg-rose-500" /> Bearish (Down)
          </span>
          {showEma && (
            <>
              <span className="inline-flex items-center gap-1">
                <span className="w-3 h-0.5 bg-sky-500" /> EMA 9
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="w-3 h-0.5 bg-amber-500" /> EMA 20
              </span>
            </>
          )}
          {vwap ? (
            <span className="inline-flex items-center gap-1">
              <span className="w-3 h-0.5 bg-violet-500" /> VWAP
            </span>
          ) : null}
        </div>
      </div>

      {/* Hover OHLC Bar */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] font-mono bg-slate-50 border border-slate-200 rounded-lg px-3 py-1.5 text-slate-700">
        {(() => {
          const item = hovered || last;
          return (
            <>
              <span className="font-semibold text-slate-900">{fmtIST(item.open_time ?? item.time) || "Latest"}</span>
              <span>O: <b>{item.open.toFixed(2)}</b></span>
              <span>H: <b className="text-emerald-700">{item.high.toFixed(2)}</b></span>
              <span>L: <b className="text-rose-700">{item.low.toFixed(2)}</b></span>
              <span>C: <b className={item.close >= item.open ? "text-emerald-700" : "text-rose-700"}>{item.close.toFixed(2)}</b></span>
            </>
          );
        })()}
      </div>

      {/* Chart Canvas */}
      <div className="w-full rounded-xl border border-slate-200 bg-white p-2 overflow-hidden">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="w-full h-64 sm:h-72 select-none"
          onMouseLeave={() => setHoverIdx(null)}
          onMouseMove={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const relX = ((e.clientX - rect.left) / rect.width) * W;
            const idx = Math.floor(((relX - padL) / plotW) * slice.length);
            if (idx >= 0 && idx < slice.length) setHoverIdx(idx);
          }}
        >
          <defs>
            <linearGradient id="cleanAreaGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={isUp ? "#10b981" : "#f43f5e"} stopOpacity="0.24" />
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
                <text x={W - padR + 6} y={y + 3} fontSize="10" fill="#64748b" fontFamily="monospace">
                  {val.toFixed(1)}
                </text>
              </g>
            );
          })}

          {/* VWAP line */}
          {vwap && vwap >= yMin && vwap <= yMax && (
            <line
              x1={padL}
              y1={toY(vwap)}
              x2={W - padR}
              y2={toY(vwap)}
              stroke="#7c3aed"
              strokeWidth={1.3}
              strokeDasharray="5 4"
            />
          )}

          {/* Candles or Area */}
          {mode === "AREA" ? (
            <>
              <path d={areaFill} fill="url(#cleanAreaGrad)" />
              <path d={areaLine} fill="none" stroke={isUp ? "#059669" : "#e11d48"} strokeWidth={2.2} />
            </>
          ) : (
            slice.map((c, idx) => {
              const x = toX(idx);
              const bull = c.close >= c.open;
              const col = bull ? "#10b981" : "#f43f5e";
              const bodyTop = Math.min(toY(c.open), toY(c.close));
              const bodyH = Math.max(2, Math.abs(toY(c.close) - toY(c.open)));
              const bw = Math.max(2.5, (plotW / slice.length) * 0.62);
              return (
                <g key={idx}>
                  <line x1={x} y1={toY(c.high)} x2={x} y2={toY(c.low)} stroke={col} strokeWidth={1.2} />
                  <rect x={x - bw / 2} y={bodyTop} width={bw} height={bodyH} fill={col} rx={1} />
                </g>
              );
            })
          )}

          {/* EMA Overlays */}
          {showEma && (
            <>
              <path d={ema9Path} fill="none" stroke="#0284c7" strokeWidth={1.4} opacity={0.9} />
              <path d={ema20Path} fill="none" stroke="#d97706" strokeWidth={1.4} opacity={0.85} />
            </>
          )}

          {/* Current Price Dashed Line + Pill */}
          <line x1={padL} y1={lastY} x2={W - padR} y2={lastY} stroke="#0284c7" strokeWidth={1} strokeDasharray="4 3" />
          <rect x={W - padR + 2} y={lastY - 9} width={66} height={18} rx={4} fill="#0284c7" />
          <text x={W - padR + 35} y={lastY + 3.5} textAnchor="middle" fontSize="10" fill="#ffffff" fontWeight="bold" fontFamily="monospace">
            {last.close.toFixed(1)}
          </text>

          {/* Hover Vertical Crosshair */}
          {hoverIdx !== null && slice[hoverIdx] && (
            <line x1={toX(hoverIdx)} y1={padT} x2={toX(hoverIdx)} y2={padT + plotH} stroke="#94a3b8" strokeDasharray="3 3" strokeWidth={1} />
          )}

          {/* Bottom Time Labels */}
          {timeTicks.map((idx) => (
            <text
              key={idx}
              x={toX(idx)}
              y={H - 8}
              textAnchor="middle"
              fontSize="10"
              fill="#64748b"
              fontFamily="monospace"
            >
              {fmtIST(slice[idx].open_time ?? slice[idx].time)}
            </text>
          ))}
        </svg>
      </div>
    </div>
  );
}
