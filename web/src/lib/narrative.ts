import type { RiskStatus } from "../components/StatusBadge";

export interface NarrativeOutput {
  status: RiskStatus;
  summary: string;
}

function fmtUsd(val: number): string {
  if (val >= 1e9) return `$${(val / 1e9).toFixed(2)}B`;
  if (val >= 1e6) return `$${(val / 1e6).toFixed(1)}M`;
  if (val >= 1e3) return `$${(val / 1e3).toFixed(0)}K`;
  return `$${val.toFixed(0)}`;
}

export function narrateOverview(
  data: {
    overall_score: number;
    overall_status: string;
    data_freshness_seconds?: number;
    rows: Array<{ protocol_name: string; composite_score: number; total_debt_usd: number }>;
  } | null | undefined,
): NarrativeOutput {
  if (!data || data.rows.length === 0) {
    return {
      status: "Watch",
      summary: "Waiting for protocol risk data. Once the first sync finishes, you will see a live safety summary here.",
    };
  }
  const staleNote =
    (data.data_freshness_seconds ?? 0) > 60
      ? ` Note: data is ${Math.round(data.data_freshness_seconds ?? 0)}s old.`
      : "";
  const totalDebt = data.rows.reduce((acc, r) => acc + r.total_debt_usd, 0);
  const riskiest = [...data.rows].sort((a, b) => b.composite_score - a.composite_score)[0];

  if (data.overall_status === "Critical") {
    return {
      status: "Critical",
      summary: `Market stress is critical (score ${data.overall_score.toFixed(0)}/100 across ${fmtUsd(totalDebt)} in loans). ${riskiest.protocol_name} is under the heaviest pressure.${staleNote}`,
    };
  }
  if (data.overall_status === "Danger") {
    return {
      status: "Danger",
      summary: `Risk is elevated (score ${data.overall_score.toFixed(0)}/100). Keep a close eye on ${riskiest.protocol_name}, which currently shows the highest stress.${staleNote}`,
    };
  }
  if (data.overall_status === "Watch") {
    return {
      status: "Watch",
      summary: `Lending markets are mostly steady (score ${data.overall_score.toFixed(0)}/100 across ${fmtUsd(totalDebt)}), with ${riskiest.protocol_name} worth watching.${staleNote}`,
    };
  }
  return {
    status: "Safe",
    summary: `DeFi lending markets look healthy right now (score ${data.overall_score.toFixed(0)}/100 across ${fmtUsd(totalDebt)} in active loans).${staleNote}`,
  };
}

export function narrateProtocol(
  data: {
    protocol_id: string;
    status: string;
    near_liquidation_count: number;
    total_debt_usd: number;
    utilization_pct: number;
    data_freshness_seconds?: number;
  } | null | undefined,
): NarrativeOutput {
  if (!data) {
    return { status: "Watch", summary: "No protocol metrics loaded yet." };
  }
  const nameMap: Record<string, string> = {
    aave_v3: "Aave v3",
    compound_v3: "Compound v3",
    maker: "MakerDAO / Sky",
    morpho_blue: "Morpho Blue",
  };
  const name = nameMap[data.protocol_id] ?? data.protocol_id;
  const staleNote =
    (data.data_freshness_seconds ?? 0) > 60
      ? ` (Data is ${Math.round(data.data_freshness_seconds ?? 0)}s old.)`
      : "";

  if (data.status === "Critical" || data.status === "Danger") {
    return {
      status: data.status,
      summary: `${name} is under stress: ${data.near_liquidation_count} wallets are close to liquidation out of ${fmtUsd(data.total_debt_usd)} borrowed (${data.utilization_pct.toFixed(0)}% pool utilization).${staleNote}`,
    };
  }
  return {
    status: data.status,
    summary: `${name} looks ${data.status === "Safe" ? "healthy" : "stable"}. ${data.near_liquidation_count} wallets are close to liquidation, and ${data.utilization_pct.toFixed(0)}% of supplied funds are currently borrowed.${staleNote}`,
  };
}

export function narrateWallet(
  data: {
    wallet_address: string;
    health_factor: number;
    risk_tier: string;
    collateral_usd: number;
    debt_usd: number;
  } | null | undefined,
): NarrativeOutput {
  if (!data) {
    return { status: "Watch", summary: "Enter or select a wallet address to inspect its loan safety." };
  }
  if (data.risk_tier === "Critical") {
    return {
      status: "Critical",
      summary: `This wallet is at immediate risk of liquidation (Health Factor ${data.health_factor.toFixed(2)}). Repay debt or add collateral to restore safety.`,
    };
  }
  if (data.risk_tier === "Danger" || data.risk_tier === "Watch") {
    return {
      status: data.risk_tier,
      summary: `This wallet has a thin safety buffer (Health Factor ${data.health_factor.toFixed(2)}) with ${fmtUsd(data.debt_usd)} borrowed against ${fmtUsd(data.collateral_usd)} collateral.`,
    };
  }
  return {
    status: "Safe",
    summary: `This wallet is well-collateralized (Health Factor ${data.health_factor.toFixed(2)}) with ${fmtUsd(data.collateral_usd)} backing ${fmtUsd(data.debt_usd)} in debt.`,
  };
}

export function narrateSimulator(
  result: {
    total_liquidated_positions: number;
    total_liquidated_usd: number;
    total_bad_debt_usd: number;
    protocol_insolvency_flag: boolean;
  } | null | undefined,
): NarrativeOutput {
  if (!result) {
    return {
      status: "Safe",
      summary: "Pick a crash preset or move the price-drop sliders below, then click Run to see how many loans would liquidate.",
    };
  }
  if (result.protocol_insolvency_flag || result.total_bad_debt_usd > 100_000) {
    return {
      status: "Critical",
      summary: `In this crash scenario, ${result.total_liquidated_positions} positions (${fmtUsd(result.total_liquidated_usd)}) would liquidate and leave ${fmtUsd(result.total_bad_debt_usd)} of unpaid bad debt.`,
    };
  }
  if (result.total_liquidated_positions > 0) {
    return {
      status: "Watch",
      summary: `This drop would liquidate ${result.total_liquidated_positions} positions (${fmtUsd(result.total_liquidated_usd)}), with minimal bad debt (${fmtUsd(result.total_bad_debt_usd)}).`,
    };
  }
  return {
    status: "Safe",
    summary: "No positions would be liquidated under this price shock.",
  };
}

export function narrateOracles(
  feeds: Array<{ symbol: string; severity: number; manipulation_suspected: boolean }> | null | undefined,
): NarrativeOutput {
  if (!feeds || feeds.length === 0) {
    return { status: "Watch", summary: "No oracle price feeds are reporting yet." };
  }
  const flagged = feeds.filter((f) => f.severity >= 45 || f.manipulation_suspected);
  if (flagged.length > 0) {
    return {
      status: "Critical",
      summary: `${flagged.length} price feed(s) (${flagged.map((f) => f.symbol).join(", ")}) show stale updates or unusual DEX price gaps.`,
    };
  }
  const watching = feeds.filter((f) => f.severity >= 20);
  if (watching.length > 0) {
    return {
      status: "Watch",
      summary: `Most price feeds are fresh; ${watching.map((f) => f.symbol).join(", ")} shows a mild spread worth watching.`,
    };
  }
  return {
    status: "Safe",
    summary: `All ${feeds.length} oracle price feeds are fresh and closely match live DEX market prices.`,
  };
}

export function narrateAlerts(
  alerts: Array<{ status: string; severity: string }> | null | undefined,
): NarrativeOutput {
  if (!alerts || alerts.length === 0) {
    return {
      status: "Safe",
      summary: "No alerts right now, which is good news. All monitored thresholds are within safe limits.",
    };
  }
  const active = alerts.filter((a) => a.status === "active");
  const critical = active.filter((a) => a.severity === "critical");
  if (critical.length > 0) {
    return {
      status: "Critical",
      summary: `${critical.length} critical alert(s) and ${active.length} total active alert(s) need attention.`,
    };
  }
  if (active.length > 0) {
    return {
      status: "Watch",
      summary: `${active.length} active alert(s) are open. Review and acknowledge or snooze them below.`,
    };
  }
  return {
    status: "Safe",
    summary: "All recent alerts have been acknowledged or resolved.",
  };
}
