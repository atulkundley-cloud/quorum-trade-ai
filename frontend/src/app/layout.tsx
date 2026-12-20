import type { Metadata, Viewport } from "next";
import "./globals.css";
import { BRANDING } from "@/config/branding";

export const metadata: Metadata = {
  title: `${BRANDING.appName} — ${BRANDING.tagline}`,
  description: "Multi-AI Unanimous Automated Crypto, Forex & Commodity Trading Platform",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: [
      { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: [{ url: "/icons/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
  appleWebApp: {
    capable: true,
    statusBarStyle: "black-translucent",
    title: "QuorumTrade",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#080d18",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="antialiased overflow-x-hidden">{children}</body>
    </html>
  );
}
