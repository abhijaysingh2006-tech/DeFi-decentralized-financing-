import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CascadeSimulatorPage } from "./CascadeSimulatorPage";

function renderSimulator() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <CascadeSimulatorPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("CascadeSimulatorPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the Recharts bar chart SVG when liquidations occur", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          job_id: "job-1",
          status: "completed",
          result: {
            total_liquidated_positions: 12,
            total_liquidated_usd: 2_500_000,
            total_bad_debt_usd: 150_000,
            protocol_insolvency_flag: false,
            summary_text: "Simulated 12 liquidations.",
            rounds: [
              { round_num: 1, newly_liquidated_count: 8, liquidated_debt_usd: 1_800_000, bad_debt_usd: 100_000, max_price_drop_pct: 20 },
              { round_num: 2, newly_liquidated_count: 4, liquidated_debt_usd: 700_000, bad_debt_usd: 50_000, max_price_drop_pct: 24 },
            ],
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const { container } = renderSimulator();
    await waitFor(() => expect(screen.getByText("Simulated 12 liquidations.")).toBeInTheDocument());
    const svg = container.querySelector("svg.recharts-surface");
    expect(svg).not.toBeNull();
    expect(container.querySelectorAll(".recharts-bar-rectangle").length).toBeGreaterThan(0);
  });

  it("renders the fallback Applied Price Drop chart SVG when 0 liquidations occur", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          job_id: "job-2",
          status: "completed",
          result: {
            total_liquidated_positions: 0,
            total_liquidated_usd: 0,
            total_bad_debt_usd: 0,
            protocol_insolvency_flag: false,
            summary_text: "0 positions liquidated.",
            rounds: [
              { round_num: 1, newly_liquidated_count: 0, liquidated_debt_usd: 0, bad_debt_usd: 0, max_price_drop_pct: 0 },
            ],
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const { container } = renderSimulator();
    await waitFor(() => expect(screen.getByText("0 positions liquidated.")).toBeInTheDocument());
    const svg = container.querySelector("svg.recharts-surface");
    expect(svg).not.toBeNull();
    expect(container.querySelectorAll(".recharts-bar-rectangle").length).toBeGreaterThan(0);
  });
});
