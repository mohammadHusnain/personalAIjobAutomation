import { act, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), del: vi.fn(), put: vi.fn(), postKeepalive: vi.fn() }));
vi.mock("../../api", async (orig) => ({ ...(await orig<typeof import("../../api")>()), api }));

import { AppProvider, useApp } from "../../context";
import { RefreshProvider } from "./refresh";

function status(lastRunId: number | null, running = false) {
  return {
    running: running ? { id: 99, trigger: "scheduled", status: "running", started_at: "", finished_at: "", summary: {}, error: "" } : null,
    last_run: lastRunId === null ? null : { id: lastRunId, trigger: "scheduled", status: "success", started_at: "", finished_at: "2026-12-08T00:00:00+00:00", summary: {}, error: "" },
    last_success_at: "", stale: false, next_run_at: "", interval_hours: 2, timezone: "Asia/Karachi",
  };
}

function Version() {
  const { dataVersion } = useApp();
  return <p>version {dataVersion}</p>;
}

async function poll() {
  // A tab becoming visible triggers an immediate status check.
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
    await new Promise((r) => setTimeout(r, 0));
  });
}

beforeEach(() => vi.clearAllMocks());

describe("RefreshProvider", () => {
  it("reloads data when a refresh finished between two checks (never seen running)", async () => {
    let current = status(4);
    api.get.mockImplementation(async (path: string) => (path === "/refresh/status" ? current : {}));
    render(<AppProvider><RefreshProvider><Version /></RefreshProvider></AppProvider>);
    await poll();
    expect(screen.getByText("version 0")).toBeInTheDocument();
    current = status(5);                     // a quick scheduled run started and ended meanwhile
    await poll();
    expect(screen.getByText("version 1")).toBeInTheDocument();
    await poll();                            // nothing new: no extra reload
    expect(screen.getByText("version 1")).toBeInTheDocument();
  });

  it("reloads once when a refresh it saw running finishes", async () => {
    let current = status(4, true);
    api.get.mockImplementation(async (path: string) => (path === "/refresh/status" ? current : {}));
    render(<AppProvider><RefreshProvider><Version /></RefreshProvider></AppProvider>);
    await poll();
    current = status(5, false);
    await poll();
    expect(screen.getByText("version 1")).toBeInTheDocument();
  });
});
