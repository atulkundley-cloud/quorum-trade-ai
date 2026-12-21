"use client";

import React, { useState } from "react";
import { apiFetch } from "@/lib/api";

interface ChatMsg {
  role: "user" | "assistant";
  text: string;
  source?: string;
  time: string;
}

const QUICK_PROMPTS = [
  "Abhi market bullish hai ya bearish?",
  "Best CE ya PE strike kaun sa lag raha hai?",
  "PCR aur Max Pain kya bata raha hai?",
  "Support aur Resistance levels batao",
];

export default function MarketAIChatBox({
  indexKey,
  timeframe,
}: {
  indexKey: string;
  timeframe: string;
}) {
  const [messages, setMessages] = useState<ChatMsg[]>([
    {
      role: "assistant",
      text: `Namaste! Main aapka ${indexKey} AI Market Assistant hoon. Mujhse trend, option chain, PCR, support/resistance, ya CE/PE setup se related koi bhi sawal puchhein.`,
      source: "ready",
      time: new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }),
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);

  const ask = async (q: string) => {
    const text = q.trim();
    if (!text || loading) return;
    const nowStr = new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" });
    setMessages((prev) => [...prev, { role: "user", text, time: nowStr }]);
    setInput("");
    setLoading(true);
    try {
      const res = await apiFetch("/api/markets/indian/chat", {
        method: "POST",
        body: JSON.stringify({ message: text, index_key: indexKey, timeframe }),
      });
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.reply || "Analysis complete.",
          source: res.source || "quant_engine",
          time: new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }),
        },
      ]);
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: `Error: ${err?.message || "Unable to fetch live AI analysis right now."}`,
          source: "error",
          time: new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }),
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="rounded-2xl border border-slate-200 bg-white shadow-sm p-5 flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-sm font-bold text-slate-900">AI Market Chat Assistant</h2>
          <p className="text-[11px] text-slate-500">
            Live {indexKey} ({timeframe}) data + Option Chain par based sawal-jawab
          </p>
        </div>
        <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-[10px] font-semibold text-emerald-700">
          LIVE DATA
        </span>
      </div>

      {/* Quick Prompt Chips */}
      <div className="flex flex-wrap gap-1.5">
        {QUICK_PROMPTS.map((q) => (
          <button
            key={q}
            type="button"
            disabled={loading}
            onClick={() => ask(q)}
            className="text-[11px] px-2.5 py-1 rounded-full bg-slate-100 hover:bg-sky-50 hover:text-sky-700 hover:border-sky-200 border border-slate-200 text-slate-700 transition-colors"
          >
            {q}
          </button>
        ))}
      </div>

      {/* Chat Messages */}
      <div className="h-64 overflow-y-auto space-y-2.5 rounded-xl border border-slate-200 bg-slate-50 p-3">
        {messages.map((m, idx) => (
          <div key={idx} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
            <div
              className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed whitespace-pre-wrap ${
                m.role === "user"
                  ? "bg-sky-600 text-white"
                  : "bg-white border border-slate-200 text-slate-800 shadow-sm"
              }`}
            >
              <div>{m.text}</div>
              <div
                className={`mt-1 text-[9px] flex items-center gap-2 ${
                  m.role === "user" ? "text-sky-100 justify-end" : "text-slate-400"
                }`}
              >
                <span>{m.time}</span>
                {m.source && m.source !== "ready" && (
                  <span className="uppercase font-semibold">{m.source}</span>
                )}
              </div>
            </div>
          </div>
        ))}
        {loading && (
          <div className="flex justify-start">
            <div className="rounded-2xl bg-white border border-slate-200 px-3.5 py-2 text-xs text-slate-500 animate-pulse">
              Live {indexKey} chart &amp; option chain analyze kar raha hoon...
            </div>
          </div>
        )}
      </div>

      {/* Input Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(input);
        }}
        className="flex gap-2"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={`Ask about ${indexKey} trend, CE/PE strike, PCR, levels...`}
          className="flex-1 rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-xs text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-sky-500"
        />
        <button
          type="submit"
          disabled={loading || !input.trim()}
          className="px-4 py-2 rounded-xl bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold disabled:opacity-50"
        >
          Send
        </button>
      </form>
    </div>
  );
}
