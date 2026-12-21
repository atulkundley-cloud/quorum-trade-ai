export const BRANDING = {
  appName: process.env.NEXT_PUBLIC_APP_NAME || "QuorumTrade AI",
  tagline: "4/4 Unanimous Multi-AI Binance Spot Terminal",
  version: "1.0.0",
};

export type MarketKey = "INDIAN" | "FOREX" | "CRYPTO";

export interface NavItem {
  label: string;
  href: string;
  section: string;
  markets?: MarketKey[];
}

export const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", href: "/", section: "Trading" },
  { label: "Live Market", href: "/market", section: "Trading", markets: ["CRYPTO"] },
  { label: "AI Monitor", href: "/ai-monitor", section: "AI Engine", markets: ["CRYPTO"] },
  { label: "AI Config", href: "/ai-config", section: "AI Engine", markets: ["CRYPTO"] },
  { label: "AI Performance", href: "/ai-performance", section: "AI Engine", markets: ["CRYPTO"] },
  { label: "Active Positions", href: "/positions", section: "Execution" },
  { label: "Open Orders", href: "/orders", section: "Execution" },
  { label: "Trade History", href: "/trades", section: "Execution" },
  { label: "Paper Trading", href: "/paper-trading", section: "Modes", markets: ["CRYPTO"] },
  { label: "Backtesting", href: "/backtesting", section: "Modes", markets: ["CRYPTO"] },
  { label: "Analytics", href: "/analytics", section: "Reports" },
  { label: "Binance API", href: "/binance", section: "Settings", markets: ["CRYPTO"] },
  { label: "Trading Settings", href: "/settings/trading", section: "Settings" },
  { label: "Risk Management", href: "/settings/risk", section: "Settings" },
  { label: "Notifications", href: "/notifications", section: "Monitoring" },
  { label: "System Logs", href: "/logs/system", section: "Monitoring" },
  { label: "Audit Logs", href: "/logs/audit", section: "Monitoring" },
  { label: "Profile", href: "/profile", section: "Account" },
  { label: "Subscription", href: "/subscription", section: "Account" },
  { label: "General Settings", href: "/settings/general", section: "Account" },
  { label: "Super Admin", href: "/admin", section: "Admin" },
];
