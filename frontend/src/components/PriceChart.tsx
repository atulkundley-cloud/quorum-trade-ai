"use client";

import React, { useMemo, useState } from "react";
import { Minus, Plus, RotateCcw } from "lucide-react";

export interface ChartCandle {
  open_time?: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume?: number;
}

type ChartPattern = "candles" | "area";

export default function PriceChart({
  candles,
  livePrice,
  height = 300,
}: {
  candles: ChartCandle[];
  livePrice?: number;
  height?: number;
}) {
  const [pattern, setPattern] = useState<ChartPattern>("area");
  const [visibleCount, setVisibleCount] = useState<number>(80);
  const [panOffset, setPanOffset] = useState<number>(0);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const total = candles?.length || 0;
  const clampedVisible = Math.min(Math.max(visibleCount, 15), Math.max(total, 15));
  const maxPan = Math.max(0, total - clampedVisible);
  const clampedPan = Math.min(panOffset, maxPan);

  const slice = useMemo(() => {
    if (!total) return [];
    const end = total - clampedPan;
    const start = Math.max(0, end - clampedVisible);
    return candles.slice(start, end);
  }, [candles, total, clampedVisible, clampedPan]);

  // Compute human-readable visible time duration from first to last visible candle
  const durationLabel = useMemo(() => {
    if (slice.length < 2 || !slice[0].open_time || !slice[slice.length - 1].open_time) {
      return `${slice.length} bars`;
    }
    const diffMs = Math.abs((slice[slice.length - 1].open_time || 0) - (slice[0].open_time || 0));
    const mins = Math.max(1, Math.round(diffMs / 60000));
    if (mins < 60) return `${mins}m window`;
    const hrs = Math.floor(mins / 60);
    const rem = mins % 60;
    return rem > 0 ? `${hrs}h ${rem}m window` : `${hrs}h window`;
  }, [slice]);

  if (!candles || candles.length === 0) {
    return (
      <div
        style={{ height }}
        className="flex items-center justify-center border border-slate-800 rounded-lg bg-[#0b1019] text-xs text-slate-500"
      >
        Loading live market chart...
      </div>
    );
  }

  const width = 840;
  const padTop = 16;
  const padBottom = 26;
  const volHeight = pattern === "candles" ? 42 : 0;
  const plotH = height - padTop - padBottom - volHeight;

  const minLow = Math.min(...slice.map((c) => c.low));
  const maxHigh = Math.max(...slice.map((c) => c.high));
  const range = maxHigh - minLow || 1;
  const maxVol = Math.max(...slice.map((c) => c.volume || 0), 1);
  const stepX = (width - 78) / slice.length; // leave 78px on right for Y-axis labels

  const yFor = (price: number) => padTop + plotH - ((price - minLow) / range) * plotH;
  const fmtPrice = (p: number) => (p < 10 ? p.toFixed(4) : p.toFixed(2));
  const fmtTime = (ms?: number) => {
    if (!ms) return "";
    const d = new Date(ms);
    return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  };

  // Simple EMA 9 overlay for clarity
  const ema9: number[] = [];
  const k9 = 2 / (9 + 1);
  slice.forEach((c, i) => {
    ema9.push(i === 0 ? c.close : c.close * k9 + ema9[i - 1] * (1 - k9));
  });

  const zoomIn = () => setVisibleCount((v) => Math.max(15, Math.round(v * 0.72)));
  const zoomOut = () => setVisibleCount((v) => Math.min(Math.max(total, 60), Math.round(v * 1.38)));
  const resetZoom = () => {
    setVisibleCount(80);
    setPanOffset(0);
  };

  const handleWheel = (e: React.WheelEvent) => {
    e.preventDefault();
    if (e.deltaY < 0) zoomIn();
    else zoomOut();
  };

  const hovered = hoverIdx !== null && slice[hoverIdx] ? slice[hoverIdx] : null;
  const areaPoints = slice.map((c, idx) => `${idx * stepX + stepX / 2},${yFor(c.close)}`).join(" ");
  const areaPolygon =
    slice.length > 0
      ? `0,${padTop + plotH} ${areaPoints} ${(slice.length - 1) * stepX + stepX / 2},${padTop + plotH}`
      : "";

  return (
    <div className="w-full bg-[#0a1322]/70 border border-[#1d3049] rounded-xl p-3 space-y-2">
      {/* Chart Toolbar: Pattern Toggle + Zoom / Time Duration */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setPattern("candles")}
            className={`px-2.5 py-1 rounded font-medium ${
              pattern === "candles"
                ? "bg-emerald-700 text-white"
                : "bg-[#090d14] text-slate-400 border border-slate-800"
            }`}
          >
            Candles + Vol
          </button>
          <button
            type="button"
            onClick={() => setPattern("area")}
            className={`px-2.5 py-1 rounded font-medium ${
              pattern === "area"
                ? "bg-cyan-700 text-white"
                : "bg-[#090d14] text-slate-400 border border-slate-800"
            }`}
          >
            Simple Area
          </button>
          <span className="px-2 py-0.5 rounded bg-[#090d14] border border-slate-800 text-slate-300 tabular-nums">
            {durationLabel}
          </span>
        </div>

        {/* Zoom & Pan Controls */}
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={() => setPanOffset((p) => Math.min(maxPan, p + 10))}
            disabled={clampedPan >= maxPan}
            className="px-2 py-1 rounded bg-[#090d14] border border-slate-800 text-slate-300 disabled:opacity-40"
            title="Scroll Left (Older)"
          >
            ◀
          </button>
          <button
            type="button"
            onClick={() => setPanOffset((p) => Math.max(0, p - 10))}
            disabled={clampedPan <= 0}
            className="px-2 py-1 rounded bg-[#090d14] border border-slate-800 text-slate-300 disabled:opacity-40"
            title="Scroll Right (Latest)"
          >
            ▶
          </button>
          <button
            type="button"
            onClick={zoomIn}
            className="p-1 rounded bg-[#090d14] border border-slate-800 text-slate-300 hover:text-white"
            title="Zoom In (Shorter Time Window)"
          >
            <Plus className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={zoomOut}
            className="p-1 rounded bg-[#090d14] border border-slate-800 text-slate-300 hover:text-white"
            title="Zoom Out (Longer Time Window)"
          >
            <Minus className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={resetZoom}
            className="p-1 rounded bg-[#090d14] border border-slate-800 text-slate-300 hover:text-white"
            title="Reset View"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Hover OHLCV Bar */}
      <div className="min-h-[16px] flex flex-wrap gap-3 text-[11px] tabular-nums text-slate-400">
        {hovered ? (
          <>
            <span className="text-slate-200">{fmtTime(hovered.open_time)}</span>
            <span>O: {fmtPrice(hovered.open)}</span>
            <span>H: {fmtPrice(hovered.high)}</span>
            <span>L: {fmtPrice(hovered.low)}</span>
            <span className={hovered.close >= hovered.open ? "text-emerald-400" : "text-rose-400"}>
              C: {fmtPrice(hovered.close)}
            </span>
            {hovered.volume !== undefined && <span>Vol: {hovered.volume.toFixed(2)}</span>}
          </>
        ) : (
          <span>Scroll or tap +/- to zoom time duration • Hover/tap bars for OHLC</span>
        )}
      </div>

      {/* SVG Interactive Chart */}
      <svg
        viewBox={`0 0 ${width} ${height}`}
        onWheel={handleWheel}
        onMouseLeave={() => setHoverIdx(null)}
        className="w-full h-auto overflow-visible select-none touch-pan-y"
      >
        <defs>
          <linearGradient id="areaGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.32" />
            <stop offset="100%" stopColor="#38bdf8" stopOpacity="0.02" />
          </linearGradient>
        </defs>

        {/* Horizontal price grid + right-side Y-axis labels */}
        {[0, 0.25, 0.5, 0.75, 1].map((t) => {
          const y = padTop + plotH * t;
          const p = maxHigh - range * t;
          return (
            <g key={t}>
              <line x1={0} y1={y} x2={width - 78} y2={y} stroke="#1e293b" strokeWidth={1} strokeDasharray="3 3" />
              <text x={width - 72} y={y + 3} fill="#64748b" fontSize={10}>
                {fmtPrice(p)}
              </text>
            </g>
          );
        })}

        {/* Area Pattern (Neural Trade Cyan Glow Curve) */}
        {pattern === "area" && slice.length > 1 && (
          <g>
            <polygon points={areaPolygon} fill="url(#areaGrad)" />
            <polyline
              fill="none"
              stroke="#6bd6ff"
              strokeWidth={2.5}
              strokeLinecap="round"
              strokeLinejoin="round"
              style={{ filter: "drop-shadow(0 0 6px rgba(97,200,255,0.5))" }}
              points={areaPoints}
            />
          </g>
        )}

        {/* Candles + Volume Pattern */}
        {pattern === "candles" && (
          <g>
            {slice.map((c, idx) => {
              const x = idx * stepX + stepX / 2;
              const bull = c.close >= c.open;
              const color = bull ? "#54f0bd" : "#ff718e";
              const yHigh = yFor(c.high);
              const yLow = yFor(c.low);
              const yOpen = yFor(c.open);
              const yClose = yFor(c.close);
              const bodyTop = Math.min(yOpen, yClose);
              const bodyH = Math.max(Math.abs(yClose - yOpen), 1.5);
              const barW = Math.min(Math.max(stepX * 0.56, 2), 12);

              const vBarH = ((c.volume || 0) / maxVol) * (volHeight - 6);
              const vBarY = padTop + plotH + volHeight - vBarH;

              return (
                <g key={idx}>
                  <line x1={x} y1={yHigh} x2={x} y2={yLow} stroke={color} strokeWidth={1.2} />
                  <rect x={x - barW / 2} y={bodyTop} width={barW} height={bodyH} fill={color} rx={1} />
                  <rect x={x - barW / 2} y={vBarY} width={barW} height={vBarH} fill={color} opacity={0.28} />
                </g>
              );
            })}
            {/* Smooth EMA 9 guide line */}
            <polyline
              fill="none"
              stroke="#f8c66b"
              strokeWidth={1.4}
              opacity={0.85}
              points={ema9.map((val, idx) => `${idx * stepX + stepX / 2},${yFor(val)}`).join(" ")}
            />
          </g>
        )}

        {/* Dynamic X-Axis Time Labels */}
        {slice.map((c, idx) => {
          const every = Math.max(1, Math.floor(slice.length / 6));
          if (idx % every !== 0 && idx !== slice.length - 1) return null;
          const x = idx * stepX + stepX / 2;
          return (
            <text key={`t-${idx}`} x={x} y={height - 6} textAnchor="middle" fill="#64748b" fontSize={10}>
              {fmtTime(c.open_time)}
            </text>
          );
        })}

        {/* Live Price Horizontal Line */}
        {livePrice && livePrice > 0 && (
          <g>
            <line
              x1={0}
              y1={yFor(livePrice)}
              x2={width - 78}
              y2={yFor(livePrice)}
              stroke="#38bdf8"
              strokeWidth={1}
              strokeDasharray="4 2"
            />
            <rect x={width - 76} y={Math.max(2, yFor(livePrice) - 9)} width={74} height={18} rx={3} fill="#0284c7" />
            <text
              x={width - 39}
              y={Math.max(14, yFor(livePrice) + 4)}
              textAnchor="middle"
              fill="#ffffff"
              fontSize={10}
              fontWeight="bold"
            >
              {fmtPrice(livePrice)}
            </text>
          </g>
        )}

        {/* Invisible Hover Targets for Crosshair */}
        {slice.map((_, idx) => (
          <rect
            key={`h-${idx}`}
            x={idx * stepX}
            y={padTop}
            width={stepX}
            height={plotH + volHeight}
            fill="transparent"
            onMouseEnter={() => setHoverIdx(idx)}
          />
        ))}
        {hoverIdx !== null && (
          <line
            x1={hoverIdx * stepX + stepX / 2}
            y1={padTop}
            x2={hoverIdx * stepX + stepX / 2}
            y2={padTop + plotH + volHeight}
            stroke="#475569"
            strokeWidth={1}
            strokeDasharray="2 2"
          />
        )}
      </svg>
    </div>
  );
}
