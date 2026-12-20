"use client";

import React, { useEffect, useState } from "react";
import { Bell, Download, Share, Smartphone, X } from "lucide-react";
import { apiFetch } from "@/lib/api";

export default function PwaInstallBanner() {
  const [installPrompt, setInstallPrompt] = useState<any>(null);
  const [isStandalone, setIsStandalone] = useState(false);
  const [isIos, setIsIos] = useState(false);
  const [showIosGuide, setShowIosGuide] = useState(false);
  const [notifPerm, setNotifPerm] = useState<string>("default");
  const [showNotifExplainer, setShowNotifExplainer] = useState(false);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;

    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }

    const standalone =
      window.matchMedia("(display-mode: standalone)").matches ||
      (window.navigator as any).standalone === true;
    setIsStandalone(standalone);

    const ua = window.navigator.userAgent.toLowerCase();
    const ios = /iphone|ipad|ipod/.test(ua) && !(window as any).MSStream;
    setIsIos(ios);

    if ("Notification" in window) {
      setNotifPerm(Notification.permission);
    }

    const onBeforeInstall = (e: Event) => {
      e.preventDefault();
      setInstallPrompt(e);
    };
    window.addEventListener("beforeinstallprompt", onBeforeInstall);
    return () => window.removeEventListener("beforeinstallprompt", onBeforeInstall);
  }, []);

  // Poll recent unread in-app notifications & dispatch deduplicated OS notifications when permitted
  useEffect(() => {
    if (typeof window === "undefined" || !("Notification" in window)) return;
    if (Notification.permission !== "granted") return;

    const seenKey = "qt_notified_ids";
    const pollAlerts = async () => {
      try {
        const list = await apiFetch<any[]>("/api/notifications");
        if (!Array.isArray(list)) return;
        const seenRaw = sessionStorage.getItem(seenKey);
        const seen = new Set<number>(seenRaw ? JSON.parse(seenRaw) : []);
        const fresh = list.filter((n) => !n.is_read && !seen.has(n.id)).slice(0, 3);
        for (const n of fresh) {
          seen.add(n.id);
          if ("serviceWorker" in navigator && navigator.serviceWorker.controller) {
            navigator.serviceWorker.ready.then((reg) => {
              reg.showNotification(n.title || "QuorumTrade AI", {
                body: n.message || "",
                icon: "/icons/icon-192.png",
                tag: `qt-alert-${n.id}`,
              });
            });
          } else {
            new Notification(n.title || "QuorumTrade AI", {
              body: n.message || "",
              icon: "/icons/icon-192.png",
              tag: `qt-alert-${n.id}`,
            });
          }
        }
        sessionStorage.setItem(seenKey, JSON.stringify(Array.from(seen).slice(-100)));
      } catch {
        // ignore if not logged in
      }
    };

    const iv = setInterval(pollAlerts, 20000);
    return () => clearInterval(iv);
  }, [notifPerm]);

  const handleInstallClick = async () => {
    if (installPrompt) {
      installPrompt.prompt();
      const choice = await installPrompt.userChoice;
      if (choice?.outcome === "accepted") {
        setInstallPrompt(null);
      }
    } else if (isIos) {
      setShowIosGuide(true);
    }
  };

  const requestNotifPermission = async () => {
    if (!("Notification" in window)) return;
    const perm = await Notification.requestPermission();
    setNotifPerm(perm);
    setShowNotifExplainer(false);
  };

  const canShowInstall = !isStandalone && (Boolean(installPrompt) || isIos);
  const canShowNotif = typeof window !== "undefined" && "Notification" in window && notifPerm === "default";

  if (dismissed || (!canShowInstall && !canShowNotif)) return null;

  return (
    <>
      <div className="mb-3 rounded-xl border border-[#28564f] bg-[#0e202b] px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 min-w-0">
          <Smartphone className="w-4 h-4 text-[#54f0bd] shrink-0" />
          <span className="text-[#cfe0f4] truncate">
            {canShowInstall
              ? "Install QuorumTrade AI as a native app on your phone or desktop."
              : "Enable alerts for AI consensus, trade fills, SL/TP & risk limits."}
          </span>
        </div>
        <div className="flex items-center gap-2">
          {canShowInstall && (
            <button
              type="button"
              onClick={handleInstallClick}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-gradient-to-r from-[#1e9d87] to-[#287fc5] text-[11px] font-semibold text-white"
            >
              <Download className="w-3.5 h-3.5" />
              {isIos ? "Install on iPhone" : "Install App"}
            </button>
          )}
          {canShowNotif && (
            <button
              type="button"
              onClick={() => setShowNotifExplainer(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#2a405c] bg-[#14243a] text-[11px] font-semibold text-[#cfe0f4] hover:border-[#54f0bd]"
            >
              <Bell className="w-3.5 h-3.5 text-[#54f0bd]" />
              Enable Alerts
            </button>
          )}
          <button
            type="button"
            onClick={() => setDismissed(true)}
            className="p-1 text-[#8294ad] hover:text-white"
            aria-label="Dismiss"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* iOS Safari Add to Home Screen Modal */}
      {showIosGuide && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="nt-card max-w-sm w-full p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-[#edf5ff]">Install on iPhone / iPad</h3>
              <button onClick={() => setShowIosGuide(false)} className="text-[#8294ad] hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            <ol className="text-xs text-[#cfe0f4] space-y-2 list-decimal list-inside">
              <li>
                Open this site in <strong>Safari</strong> and tap the{" "}
                <Share className="w-3.5 h-3.5 inline text-[#61c8ff]" /> <strong>Share</strong> button.
              </li>
              <li>
                Scroll down and tap <strong>Add to Home Screen</strong>.
              </li>
              <li>
                Tap <strong>Add</strong> to launch QuorumTrade AI full-screen without browser bars.
              </li>
            </ol>
            <p className="text-[11px] text-[#8294ad]">
              Note: On iOS, push notifications work after adding to Home Screen (iOS 16.4+); background trading runs on our cloud worker, not inside iOS Safari.
            </p>
          </div>
        </div>
      )}

      {/* Push Notification Benefit Explainer Modal */}
      {showNotifExplainer && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="nt-card max-w-sm w-full p-5 space-y-3">
            <div className="flex items-center gap-2 text-[#54f0bd] font-bold text-sm">
              <Bell className="w-4 h-4" />
              Enable Real-Time Trading Alerts
            </div>
            <p className="text-xs text-[#cfe0f4] leading-relaxed">
              Get instant notifications only for critical events:
            </p>
            <ul className="text-xs text-[#8294ad] space-y-1 list-disc list-inside">
              <li>Unanimous AI consensus generated</li>
              <li>Trade executed, Stop-Loss / Take-Profit triggered</li>
              <li>Daily loss limit reached or Engine stopped</li>
              <li>Binance connection lost</li>
            </ul>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowNotifExplainer(false)}
                className="px-3 py-1.5 rounded-lg border border-[#2a405c] bg-[#14243a] text-xs text-[#cfe0f4]"
              >
                Not Now
              </button>
              <button
                type="button"
                onClick={requestNotifPermission}
                className="px-3.5 py-1.5 rounded-lg bg-gradient-to-r from-[#1e9d87] to-[#287fc5] text-xs font-semibold text-white"
              >
                Allow Notifications
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
