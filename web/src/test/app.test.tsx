import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { EcosystemHeatmap } from "../components/EcosystemHeatmap";
import { StatusBadge } from "../components/StatusBadge";

describe("DeFi Risk Engine UI components", () => {
  it("renders StatusBadge with icon + text (never color alone)", () => {
    render(<StatusBadge status="Safe" showDot />);
    expect(screen.getByText("Safe")).toBeInTheDocument();
    expect(screen.getByLabelText("Status: Safe")).toBeInTheDocument();
  });

  it("renders EcosystemHeatmap CSS grid and handles cell click", () => {
    const onSelect = vi.fn();
    render(
      <MemoryRouter>
        <EcosystemHeatmap
          rows={[
            {
              chain_id: 1,
              protocol_id: "aave_v3",
              protocol_name: "Aave v3",
              market_id: "aave_v3_core",
              composite_score: 22.5,
              status: "Safe",
              total_collateral_usd: 1_000_000,
              total_debt_usd: 500_000,
              cells: [
                { metric: "oracle", label: "Oracle", score: 10, status: "Safe", tooltip: "Fresh" },
                { metric: "liquidity", label: "Liquidity", score: 50, status: "Danger", tooltip: "Util" },
                { metric: "concentration", label: "Concentration", score: 15, status: "Safe", tooltip: "HHI" },
                { metric: "cascade", label: "Cascade", score: 20, status: "Safe", tooltip: "Shock" },
                { metric: "near_liquidation", label: "Near-Liq", score: 12, status: "Safe", tooltip: "HF" },
              ],
            },
          ]}
          onSelectScore={onSelect}
        />
      </MemoryRouter>,
    );
    expect(screen.getByText("Aave v3")).toBeInTheDocument();
    screen.getByText("10").click();
    expect(onSelect).toHaveBeenCalledTimes(1);
  });
});
