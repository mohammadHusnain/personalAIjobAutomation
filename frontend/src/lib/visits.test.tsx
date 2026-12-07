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

describe("patchCachedJobs", () => {
  it("updates the job in cached lists and job pages, leaving other jobs alone", async () => {
    const { patchCachedJobs, prefetchApi } = await import("../context");
    api.get.mockImplementation(async (path: string) =>
      path.startsWith("/jobs?")
        ? { items: [{ job_id: "a", visited: false, saved: false }, { job_id: "b", visited: false, saved: false }] }
        : { job: { job_id: "a" }, visit: { visited: false, visit_count: 0 }, saved_at: "" });
    prefetchApi("/jobs?x=1");
    prefetchApi("/jobs/a");
    await new Promise((r) => setTimeout(r, 0));
    patchCachedJobs("a", { visited: true, visit_count: 1, saved: true, saved_at: "T" });
    // A component mounting now gets the patched copy straight from the cache.
    const { useApi } = await import("../context");
    const list = renderHook(() => useApi<{ items: { job_id: string; visited: boolean; saved: boolean }[] }>("/jobs?x=1"), { wrapper });
    const detail = renderHook(() => useApi<{ visit: { visit_count: number }; saved_at: string }>("/jobs/a"), { wrapper });
    expect(list.result.current.data?.items).toEqual([
      { job_id: "a", visited: true, visit_count: 1, saved: true, saved_at: "T" },
      { job_id: "b", visited: false, saved: false },
    ]);
    expect(detail.result.current.data?.visit.visit_count).toBe(1);
    expect(detail.result.current.data?.saved_at).toBe("T");
  });
});
