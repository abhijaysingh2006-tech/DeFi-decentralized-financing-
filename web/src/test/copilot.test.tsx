import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { CopilotChat } from "../components/CopilotChat";
import { CopilotDrawer } from "../components/CopilotDrawer";

function Wrapper() {
  const [open, setOpen] = useState(false);
  return (
    <MemoryRouter>
      <CopilotDrawer open={open} onOpenChange={setOpen} />
    </MemoryRouter>
  );
}

describe("Risk Copilot UI", () => {
  it("opens chat drawer from floating Ask Copilot button and shows suggested questions", () => {
    render(<Wrapper />);
    const btn = screen.getByRole("button", { name: /Ask Copilot/i });
    fireEvent.click(btn);
    expect(screen.getByRole("dialog", { name: /Risk Copilot Chat/i })).toBeInTheDocument();
    expect(screen.getByText(/Ask me anything about lending-protocol risk/i)).toBeInTheDocument();
    expect(screen.getByText("Is the market safe right now?")).toBeInTheDocument();
  });

  it("streams 3 distinct answers in one conversation", async () => {
    const replies = ["Market is Watch.", "Health Factor is a buffer.", "Oracles are fresh."];
    let idx = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/v1/agent/health")) {
          return new Response(JSON.stringify({ engine: "llm", llm_provider: "gemini", preflight: { ok: true } }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        const msg = replies[idx++];
        const sse = `event: token\r\ndata: {"text":"${msg}"}\r\n\r\nevent: done\r\ndata: {"provider":"offline"}\r\n\r\n`;
        const stream = new ReadableStream({
          start(controller) {
            controller.enqueue(new TextEncoder().encode(sse));
            controller.close();
          },
        });
        return new Response(stream, { status: 200 });
      }),
    );

    render(
      <MemoryRouter>
        <CopilotChat />
      </MemoryRouter>,
    );
    const input = screen.getByLabelText("Ask Risk Copilot");
    const pairs: [string, RegExp][] = [
      ["Q1", /Market is Watch\./],
      ["Q2", /is a buffer\./],
      ["Q3", /Oracles are fresh\./],
    ];
    for (const [q, expected] of pairs) {
      fireEvent.change(input, { target: { value: q } });
      fireEvent.click(screen.getByLabelText("Send message"));
      await waitFor(() => {
        expect(screen.getByText(expected)).toBeInTheDocument();
      });
    }
    vi.unstubAllGlobals();
  });
});
