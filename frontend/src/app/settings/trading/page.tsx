"use client";

import React, { useEffect, useState } from "react";
import AppShell from "@/components/AppShell";
import { apiFetch } from "@/lib/api";

export default function TradingSettingsPage() {
  const [settings, setSettings] = useState<any>(null);
  const [marketState, setMarketState] = useState<any>(null);
  const [mktPrefs, setMktPrefs] = useState({
    active_market: "CRYPTO",
    indian_default_index: "NIFTY",
    indian_trading_style: "SCALPING",
    forex_default_pair: "EURUSD",
    paper_capital_indian_inr: 100000,
    paper_capital_forex_usd: 1000,
  });
  const [pairsText, setPairsText] = useState("BTCUSDT,ETHUSDT,SOLUSDT");
  const [msg, setMsg] = useState("");
  const [liveConfirm, setLiveConfirm] = useState({
    confirm_capital_and_risk: false,
    confirm_spot_only_no_leverage: false,
    confirm_india_compliance_responsibility: false,
  });

  const load = async () => {
    const [s, ms] = await Promise.all([
      apiFetch("/api/settings/trading"),
      apiFetch("/api/markets/state").catch(() => null),
    ]);
    setSettings(s);
    setPairsText((s.supported_pairs || []).join(","));
    if (ms) {
      setMarketState(ms);
      setMktPrefs({
        active_market: ms.active_market || "CRYPTO",
        indian_default_index: ms.market_preferences?.indian_default_index || "NIFTY",
        indian_trading_style: ms.market_preferences?.indian_trading_style || "SCALPING",
        forex_default_pair: ms.market_preferences?.forex_default_pair || "EURUSD",
        paper_capital_indian_inr: ms.paper_accounts?.INDIAN?.initial_balance ?? 100000,
        paper_capital_forex_usd: ms.paper_accounts?.FOREX?.initial_balance ?? 1000,
      });
    }
  };

  useEffect(() => {
    load().catch(() => {});
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg("");
    try {
      await apiFetch("/api/settings/trading", {
        method: "PUT",
        body: JSON.stringify({
          trading_mode: settings.trading_mode,
          primary_timeframe: settings.primary_timeframe,
          strategy_enabled: settings.strategy_enabled !== false,
          usdt_inr_rate: Number(settings.usdt_inr_rate),
          supported_pairs: pairsText.split(",").map((x) => x.trim().toUpperCase()).filter(Boolean),
          auto_scan_all_market: Boolean(settings.auto_scan_all_market),
          telegram_enabled: settings.telegram_enabled,
          telegram_chat_id: settings.telegram_chat_id,
          email_notifications_enabled: settings.email_notifications_enabled,
          notification_email: settings.notification_email,
        }),
      });
      setMsg("Trading settings saved.");
      await load();
    } catch (err: any) {
      setMsg(`Error: ${err.message}`);
    }
  };

  const activateLive = async () => {
    setMsg("");
    try {
      const res = await apiFetch("/api/settings/live-activate", {
        method: "POST",
        body: JSON.stringify(liveConfirm),
      });
      setMsg(res.message);
      await load();
    } catch (err: any) {
      setMsg(`Live activation blocked: ${err.message}`);
    }
  };

  if (!settings) return <AppShell title="Trading Settings"><div className="text-xs text-slate-400">Loading...</div></AppShell>;

  return (
    <AppShell title="Trading Settings">
      <div className="space-y-5 max-w-4xl">
        {msg && <div className="p-3 rounded bg-[#0d131d] border border-slate-700 text-xs text-slate-200">{msg}</div>}

        <form onSubmit={save} className="bg-[#0d131d] border border-slate-800 rounded-lg p-5 space-y-4 text-xs">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-slate-400 mb-1">Trading Mode (PAPER is default)</label>
              <select
                value={settings.trading_mode}
                onChange={(e) => setSettings({ ...settings, trading_mode: e.target.value })}
                className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
              >
                <option value="PAPER">PAPER TRADING (Recommended Default)</option>
                <option value="BACKTEST">BACKTEST</option>
                <option value="LIVE" disabled={!settings.live_trading_enabled}>
                  LIVE AUTO TRADING {settings.live_trading_enabled ? "" : "(Verify Below First)"}
                </option>
              </select>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Primary Timeframe</label>
              <select
                value={settings.primary_timeframe}
                onChange={(e) => setSettings({ ...settings, primary_timeframe: e.target.value })}
                className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
              >
                <option value="1m">1 Minute (with 5m & 15m HTF)</option>
                <option value="3m">3 Minutes</option>
                <option value="5m">5 Minutes</option>
                <option value="15m">15 Minutes</option>
              </select>
            </div>
            <div>
              <label className="block text-slate-400 mb-1">Supported Pairs (comma-separated)</label>
              <input
                type="text"
                value={pairsText}
                onChange={(e) => setPairsText(e.target.value)}
                className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
              />
            </div>
            <div>
              <label className="block text-slate-400 mb-1">
                Verified USDT/INR Conversion Rate <span className="text-emerald-400">(Live Market Auto-Sync)</span>
              </label>
              <input
                type="number"
                step="0.01"
                value={settings.usdt_inr_rate}
                onChange={(e) => setSettings({ ...settings, usdt_inr_rate: e.target.value })}
                className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
              />
              <p className="text-[10px] text-slate-500 mt-1">Automatically fetched from live USD/INR FX market (never assumes INR = USDT).</p>
            </div>
          </div>

          <div className="border-t border-slate-800 pt-4 space-y-3">
            <label className="flex items-start gap-2 text-slate-200 font-medium">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={settings.strategy_enabled !== false}
                onChange={(e) => setSettings({ ...settings, strategy_enabled: e.target.checked })}
              />
              <span>
                Enable Technical Strategy Filter (EMA / RSI / MACD / Volume / Net R:R)
                <span className="block text-[11px] font-normal text-slate-400">
                  Turn OFF to execute trades based purely on unanimous AI decisions (Risk Engine limits still apply).
                </span>
              </span>
            </label>
            <label className="flex items-center gap-2 text-slate-200 font-medium">
              <input
                type="checkbox"
                checked={Boolean(settings.auto_scan_all_market)}
                onChange={(e) => setSettings({ ...settings, auto_scan_all_market: e.target.checked })}
              />
              Auto-Scan Entire Binance Spot Market (Top Scalping Setups)
            </label>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <label className="flex items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={settings.telegram_enabled}
                onChange={(e) => setSettings({ ...settings, telegram_enabled: e.target.checked })}
              />
              Enable Telegram Notifications
            </label>
            <input
              type="text"
              placeholder="Telegram Chat ID"
              value={settings.telegram_chat_id || ""}
              onChange={(e) => setSettings({ ...settings, telegram_chat_id: e.target.value })}
              className="px-3 py-1.5 rounded bg-[#090d14] border border-slate-700 text-slate-100"
            />
            </div>
          </div>

          <button type="submit" className="px-4 py-2 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-semibold">
            Save Trading Settings
          </button>
        </form>

        {/* Live Mode Safety Gate */}
        <div className="bg-[#0d131d] border border-rose-900/60 rounded-lg p-5 space-y-3 text-xs">
          <h2 className="text-sm font-semibold text-rose-300">Live Auto-Trading Activation Gate</h2>
          <p className="text-slate-400">
            Live mode is disabled by default. Requires verified Binance Live Spot API (withdrawals disabled), all 4 AIs configured, and explicit user confirmations.
          </p>
          <div className="space-y-2">
            <label className="flex items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={liveConfirm.confirm_capital_and_risk}
                onChange={(e) => setLiveConfirm({ ...liveConfirm, confirm_capital_and_risk: e.target.checked })}
              />
              I have verified my capital, loss limits, and position sizing settings.
            </label>
            <label className="flex items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={liveConfirm.confirm_spot_only_no_leverage}
                onChange={(e) => setLiveConfirm({ ...liveConfirm, confirm_spot_only_no_leverage: e.target.checked })}
              />
              I understand this platform executes Spot-only orders (no leverage/futures) and profits are never guaranteed.
            </label>
            <label className="flex items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={liveConfirm.confirm_india_compliance_responsibility}
                onChange={(e) => setLiveConfirm({ ...liveConfirm, confirm_india_compliance_responsibility: e.target.checked })}
              />
              I take responsibility for verifying Indian legal, regulatory, VDA tax, and reporting compliance.
            </label>
          </div>
          <button
            type="button"
            onClick={activateLive}
            className="px-4 py-1.5 rounded bg-rose-700 hover:bg-rose-600 text-white font-semibold"
          >
            Verify & Unlock Live Mode
          </button>
        </div>

        {/* Multi-Market Preferences */}
        {marketState && (
          <div className="bg-[#0d131d] border border-slate-800 rounded-lg p-5 space-y-4 text-xs">
            <h2 className="text-sm font-semibold text-sky-300">Multi-Market Preferences &amp; Paper Capital</h2>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div>
                <label className="block text-slate-400 mb-1">Default Active Market</label>
                <select
                  value={mktPrefs.active_market}
                  onChange={(e) => setMktPrefs({ ...mktPrefs, active_market: e.target.value })}
                  className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
                >
                  <option value="INDIAN">Indian Stock Market (NSE/BSE)</option>
                  <option value="FOREX">Forex Market</option>
                  <option value="CRYPTO">Cryptocurrency Market</option>
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Indian Default Index</label>
                <select
                  value={mktPrefs.indian_default_index}
                  onChange={(e) => setMktPrefs({ ...mktPrefs, indian_default_index: e.target.value })}
                  className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
                >
                  <option value="NIFTY">NIFTY 50</option>
                  <option value="BANKNIFTY">BANK NIFTY</option>
                  <option value="SENSEX">SENSEX</option>
                  <option value="FINNIFTY">FINNIFTY</option>
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Indian Trading Style</label>
                <select
                  value={mktPrefs.indian_trading_style}
                  onChange={(e) => setMktPrefs({ ...mktPrefs, indian_trading_style: e.target.value })}
                  className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
                >
                  <option value="SCALPING">Scalping (1m-15m)</option>
                  <option value="INTRADAY">Intraday (15m-60m)</option>
                  <option value="POSITIONAL">Positional (1h+)</option>
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Forex Default Pair</label>
                <select
                  value={mktPrefs.forex_default_pair}
                  onChange={(e) => setMktPrefs({ ...mktPrefs, forex_default_pair: e.target.value })}
                  className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
                >
                  <option value="EURUSD">EUR/USD</option>
                  <option value="GBPUSD">GBP/USD</option>
                  <option value="USDJPY">USD/JPY</option>
                  <option value="USDCHF">USD/CHF</option>
                  <option value="AUDUSD">AUD/USD</option>
                  <option value="USDCAD">USD/CAD</option>
                  <option value="NZDUSD">NZD/USD</option>
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Indian Paper Capital (INR)</label>
                <input
                  type="number"
                  value={mktPrefs.paper_capital_indian_inr}
                  onChange={(e) => setMktPrefs({ ...mktPrefs, paper_capital_indian_inr: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">Forex Paper Capital (USD)</label>
                <input
                  type="number"
                  value={mktPrefs.paper_capital_forex_usd}
                  onChange={(e) => setMktPrefs({ ...mktPrefs, paper_capital_forex_usd: Number(e.target.value) })}
                  className="w-full px-3 py-2 rounded bg-[#090d14] border border-slate-700 text-slate-100"
                />
              </div>
            </div>
            <button
              type="button"
              onClick={async () => {
                await apiFetch("/api/markets/preferences", {
                  method: "PUT",
                  body: JSON.stringify(mktPrefs),
                });
                setMsg("Multi-market preferences updated.");
                await load();
              }}
              className="px-4 py-1.5 rounded bg-sky-600 hover:bg-sky-500 text-white font-semibold"
            >
              Save Market Preferences
            </button>
          </div>
        )}
      </div>
    </AppShell>
  );
}
