import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Layout } from "../components/Layout";
import { DataModeProvider } from "../hooks/useDataMode";
import { UserModeProvider } from "../hooks/useUserMode";

function renderLayout(initialUrl = "/?mode=demo") {
  window.history.replaceState({}, "", initialUrl);
  localStorage.setItem("defi_risk_tour_done", "1");
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <DataModeProvider>
        <UserModeProvider>
          <MemoryRouter>
            <Layout>
              <div>Dashboard Body</div>
            </Layout>
          </MemoryRouter>
        </UserModeProvider>
      </DataModeProvider>
    </QueryClientProvider>,
  );
}

describe("Live <-> Demo top-bar switch", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
  });

  it("shows Demo presenter buttons only in Demo mode and switches cleanly to Live", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          as_of: new Date().toISOString(),
          data_freshness_seconds: 0,
          data_source: "demo",
          default_mode: "live",
          active_mode: "demo",
          live: {
            available: true,
            reason: null,
            last_updated: new Date().toISOString(),
            freshness_seconds: 3,
            stale: false,
            latest_block: 26593855,
            indexed_block: 26593855,
            block_lag: 0,
            bootstrap_status: "synced",
            bootstrap_progress_pct: 100,
            position_count: 42,
          },
          demo: {
            available: true,
            reason: null,
            last_updated: new Date().toISOString(),
            freshness_seconds: 1,
            stale: false,
            position_count: 2000,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderLayout("/?mode=demo");
    expect(screen.getByRole("button", { name: /Simulate market crash/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Reset demo/i })).toBeInTheDocument();

    const liveRadio = screen.getByRole("radio", { name: /Live/i });
    fireEvent.click(liveRadio);

    await waitFor(() => {
      expect(screen.queryByRole("button", { name: /Simulate market crash/i })).not.toBeInTheDocument();
    });
    expect(window.location.search).toContain("mode=live");
  });

  it("disables Live radio with reason tooltip when live mode is unavailable", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          as_of: new Date().toISOString(),
          data_freshness_seconds: 0,
          data_source: "demo",
          default_mode: "demo",
          active_mode: "demo",
          live: {
            available: false,
            reason: "No RPC key configured",
            last_updated: null,
            freshness_seconds: null,
            stale: false,
            latest_block: 0,
            indexed_block: 0,
            block_lag: 0,
            bootstrap_status: "idle",
            bootstrap_progress_pct: 0,
            position_count: 0,
          },
          demo: {
            available: true,
            reason: null,
            last_updated: new Date().toISOString(),
            freshness_seconds: 1,
            stale: false,
            position_count: 2000,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    renderLayout("/?mode=demo");
    const liveRadio = screen.getByRole("radio", { name: /Live/i });
    await waitFor(() => expect(liveRadio).toBeDisabled());
    expect(liveRadio).toHaveAttribute("title", "No RPC key configured");
  });
});
