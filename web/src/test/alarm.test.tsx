import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AlarmOverlay } from "../components/AlarmOverlay";
import { AlarmProvider } from "../hooks/useAlarm";
import { DataModeProvider } from "../hooks/useDataMode";

describe("In-App Alarm System", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
  });

  it("shows Critical full-screen alarm modal in Demo mode and silences on Acknowledge", async () => {
    window.history.replaceState({}, "", "/?mode=demo");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/v1/mode/status")) {
        return new Response(
          JSON.stringify({
            live: { available: true, position_count: 42 },
            demo: { available: true, position_count: 2000 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/ack")) {
        return new Response(JSON.stringify({ status: "acknowledged" }), { status: 200 });
      }
      return new Response(
        JSON.stringify({
          alerts: [
            {
              id: 99,
              rule_id: 1,
              scope_key: "1:aave_v3:0x123",
              severity: "critical",
              status: "active",
              message: "Crash Alert: HF=0.95 on Aave v3",
              metric_value: 0.95,
              threshold: 1.05,
              created_at: new Date().toISOString(),
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <DataModeProvider>
          <AlarmProvider>
            <MemoryRouter>
              <AlarmOverlay />
            </MemoryRouter>
          </AlarmProvider>
        </DataModeProvider>
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    });
    expect(screen.getByText(/DEMO ALARM/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Crash Alert: HF=0.95 on Aave v3/i).length).toBeGreaterThanOrEqual(1);

    fireEvent.click(screen.getByRole("button", { name: /^Acknowledge$/i }));
    await waitFor(() => {
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    });
  });
});
