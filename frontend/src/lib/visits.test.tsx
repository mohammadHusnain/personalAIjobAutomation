import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  del: vi.fn(),
  postKeepalive: vi.fn(),
  put: vi.fn(),
}));
vi.mock("../api", async (orig) => ({ ...(await orig<typeof import("../api")>()), api }));

import { AppProvider } from "../context";
import { NOT_VISITED, patchJob, useJobActions, type JobPatch } from "./visits";

const wrapper = ({ children }: { children: ReactNode }) => <AppProvider>{children}</AppProvider>;

function setup() {
  const patches: JobPatch[] = [];
  const hook = renderHook(() => useJobActions((_id, p) => patches.push(p)), { wrapper });
  return { hook, patches };
}

beforeEach(() => {
  vi.clearAllMocks();
  api.get.mockResolvedValue({});
});

describe("optimistic visit", () => {
  it("marks visited at once, then reconciles with what the server saved", async () => {
    api.postKeepalive.mockResolvedValue({ visit: { visited: true, visit_count: 3, first_visited_at: "A", last_visited_at: "B" } });
    const { hook, patches } = setup();
    await act(() => hook.result.current.recordVisit("j1", { ...NOT_VISITED, visit_count: 2, visited: true, first_visited_at: "A" }));
    expect(patches[0]).toMatchObject({ visited: true, visit_count: 3, first_visited_at: "A" });   // optimistic
    expect(patches[1]).toEqual({ visited: true, visit_count: 3, first_visited_at: "A", last_visited_at: "B" });
    expect(api.postKeepalive).toHaveBeenCalledWith("/jobs/j1/visit");
  });

  it("rolls back and reports an error when the server fails", async () => {
    api.postKeepalive.mockRejectedValue(new Error("offline"));
    const { hook, patches } = setup();
    await act(() => hook.result.current.recordVisit("j1", NOT_VISITED));
    expect(patches.at(-1)).toEqual(NOT_VISITED);
    await waitFor(() => expect(document.body.textContent).toContain("isn't marked as visited"));
  });
});

describe("optimistic save", () => {
  it("saves and unsaves through POST / DELETE", async () => {
    api.post.mockResolvedValue({ saved: true, saved_at: "T" });
    api.del.mockResolvedValue({ saved: false, saved_at: "" });
    const { hook, patches } = setup();
    await act(() => hook.result.current.toggleSave("j1", { saved: false, saved_at: "" }));
    expect(api.post).toHaveBeenCalledWith("/jobs/j1/save");
    expect(patches.at(-1)).toEqual({ saved: true, saved_at: "T" });
    await act(() => hook.result.current.toggleSave("j1", { saved: true, saved_at: "T" }));
    expect(api.del).toHaveBeenCalledWith("/jobs/j1/save");
    expect(patches.at(-1)).toEqual({ saved: false, saved_at: "" });
  });

  it("never shows a false saved state", async () => {
    api.post.mockRejectedValue(new Error("boom"));
    const { hook, patches } = setup();
    await act(() => hook.result.current.toggleSave("j1", { saved: false, saved_at: "" }));
    expect(patches.at(-1)).toEqual({ saved: false, saved_at: "" });
    await waitFor(() => expect(document.body.textContent).toContain("nothing changed"));
  });
});

describe("patchJob", () => {
  it("patches one job and reports counter changes", () => {
    const items = [
      { job_id: "a", ...NOT_VISITED, saved: false, saved_at: "" },
      { job_id: "b", ...NOT_VISITED, saved: true, saved_at: "x" },
    ];
    const r = patchJob(items, "a", { visited: true, visit_count: 1, saved: true });
    expect(r.visitedDelta).toBe(1);
    expect(r.savedDelta).toBe(1);
    expect(r.items[1]).toBe(items[1]);
  });
});
