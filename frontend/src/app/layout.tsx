import type { Metadata } from "next";
import "./globals.css";
import { BRANDING } from "@/config/branding";

export const metadata: Metadata = {
  title: `${BRANDING.appName} — ${BRANDING.tagline}`,
  description: "Multi-AI Unanimous Automated Binance Spot Crypto Trading Platform",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="antialiased">{children}</body>
    </html>
  );
}
