"use client";

import React from "react";
import AppShell from "@/components/AppShell";
import LiveOpenPositions from "@/components/LiveOpenPositions";

export default function ActivePositionsPage() {
  return (
    <AppShell title="Active Spot Positions (Live P&L)">
      <LiveOpenPositions />
    </AppShell>
  );
}
