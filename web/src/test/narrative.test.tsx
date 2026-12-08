import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { Term } from "../components/Term";
import { validateWalletAddress } from "../components/CheckMyWallet";
import {
  narrateAlerts,
  narrateOracles,
  narrateOverview,
  narrateProtocol,
  narrateSimulator,
  narrateWallet,
} from "../lib/narrative";

describe("narrative.ts template engine", () => {
  it("handles empty, stale, and critical overview states", () => {
    expect(narrateOverview(null).summary).toContain("Waiting for protocol risk data");
    const stale = narrateOverview({
      overall_score: 22,
      overall_status: "Safe",
      data_freshness_seconds: 95,
      rows: [{ protocol_name: "Aave v3", composite_score: 22, total_debt_usd: 10_000_000 }],
    });
    expect(stale.summary).toContain("95s old");
    const crit = narrateOverview({
      overall_score: 84,
      overall_status: "Critical",
      rows: [{ protocol_name: "MakerDAO / Sky", composite_score: 88, total_debt_usd: 50_000_000 }],
    });
    expect(crit.status).toBe("Critical");
    expect(crit.summary).toContain("MakerDAO / Sky");
  });

  it("narrates protocol, wallet, simulator, oracles, and empty alerts", () => {
    expect(
      narrateProtocol({
        protocol_id: "aave_v3",
        status: "Safe",
        near_liquidation_count: 3,
        total_debt_usd: 4_200_000,
        utilization_pct: 62,
      }).summary,
    ).toContain("Aave v3 looks healthy");

    expect(
      narrateWallet({
        wallet_address: "0x1",
        health_factor: 0.98,
        risk_tier: "Critical",
        collateral_usd: 1000,
        debt_usd: 900,
      }).status,
    ).toBe("Critical");

    expect(narrateSimulator(null).summary).toContain("click Run");
    expect(narrateOracles([]).summary).toContain("No oracle price feeds");
    expect(narrateAlerts([]).summary).toBe(
      "No alerts right now, which is good news. All monitored thresholds are within safe limits.",
    );
  });
});

describe("<Term> glossary tooltip", () => {
  it("renders underlined term and opens tooltip with Learn more link", () => {
    render(
      <MemoryRouter>
        <Term id="health-factor" />
      </MemoryRouter>,
    );
    const btn = screen.getByRole("button", { name: /Definition of Health Factor/i });
    fireEvent.click(btn);
    expect(screen.getByRole("tooltip")).toBeInTheDocument();
    expect(screen.getByText(/Learn more/i)).toHaveAttribute("href", "/learn#health-factor");
  });
});

describe("validateWalletAddress", () => {
  it("validates 0x addresses and ENS rules by mode", () => {
    expect(validateWalletAddress("0x0000000000000000000000000000000000000001", "demo")).toBeNull();
    expect(validateWalletAddress("not-an-address", "demo")).not.toBeNull();
    expect(validateWalletAddress("vitalik.eth", "demo")).not.toBeNull();
    expect(validateWalletAddress("vitalik.eth", "live")).toBeNull();
  });
});
