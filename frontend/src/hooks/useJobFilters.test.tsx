import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  BASE_DEFAULTS, activeChips, apiQuery, filtersToParams, parseFilters, useJobFilters, type JobFilters,
} from "./useJobFilters";

const SAVED_DEFAULTS: JobFilters = { ...BASE_DEFAULTS, within: 30, sort: "saved" };

describe("URL <-> filters", () => {
  it("round-trips every filter and keeps defaults out of the URL", () => {
    const f: JobFilters = {
      ...BASE_DEFAULTS, q: "react", role: "frontend", location: "lahore_hybrid", experience: "0-1",
      within: 7, source: "lever", visited: "no", saved: "yes", sort: "posted", page: 3,
    };
    const params = filtersToParams(f, BASE_DEFAULTS);
    expect(params.get("role_family")).toBe("frontend");
    expect(params.get("location_class")).toBe("lahore_hybrid");
    expect(parseFilters(params, BASE_DEFAULTS)).toEqual(f);
    expect(filtersToParams(BASE_DEFAULTS, BASE_DEFAULTS).toString()).toBe("");
  });

  it("ignores invalid windows, sorts and pages", () => {
    const f = parseFilters(new URLSearchParams("within=999&sort=hack&page=-2"), BASE_DEFAULTS);
    expect(f.within).toBe(1);
    expect(f.sort).toBe("score");
    expect(f.page).toBe(1);
  });

  it("builds the API query with every active filter combined", () => {
    const q = new URLSearchParams(apiQuery({ ...BASE_DEFAULTS, role: "backend", experience: "1-2", visited: "no", q: " api " }, 25).split("?")[1]);
    expect(Object.fromEntries(q)).toMatchObject({
      role_family: "backend", experience: "1-2", visited: "no", q: "api", posted_within: "1",
      page: "1", page_size: "25", hide_inactive: "1", sort: "score",
    });
  });

  it("locked page filters always apply and are not removable chips", () => {
    const q = apiQuery({ ...SAVED_DEFAULTS, saved: "" }, 25, { saved: "yes" });
    expect(q).toContain("saved=yes");
    const chips = activeChips({ ...SAVED_DEFAULTS, saved: "yes", role: "product" }, SAVED_DEFAULTS, {}, { saved: "yes" });
    expect(chips.map((c) => c.key)).toEqual(["role"]);
  });

  it("the Needs check view drops hide_inactive", () => {
    expect(apiQuery({ ...BASE_DEFAULTS, status: "Unverified" }, 25)).not.toContain("hide_inactive");
  });
});

describe("useJobFilters", () => {
  beforeEach(() => sessionStorage.clear());

  function setup(initial = "/jobs") {
    let location = "";
    const wrapper = ({ children }: { children: ReactNode }) => (
      <MemoryRouter initialEntries={[initial]}>
        {children}
        <LocationSpy onChange={(l) => { location = l; }} />
      </MemoryRouter>
    );
    const hook = renderHook(() => useJobFilters({ defaults: BASE_DEFAULTS, storageKey: "t" }), { wrapper });
    return { hook, location: () => location };
  }

  it("changing a filter returns to page 1", () => {
    const { hook, location } = setup("/jobs?page=4&role_family=frontend");
    expect(hook.result.current.filters.page).toBe(4);
    act(() => hook.result.current.set("experience", "0-1"));
    expect(hook.result.current.filters.page).toBe(1);
    expect(location()).toContain("experience=0-1");
    expect(location()).not.toContain("page=");
  });

  it("remove() clears one filter, reset() restores every default", () => {
    const { hook, location } = setup("/jobs?role_family=frontend&visited=no&within=7");
    act(() => hook.result.current.remove("visited"));
    expect(hook.result.current.filters.visited).toBe("");
    expect(hook.result.current.filters.role).toBe("frontend");
    act(() => hook.result.current.reset());
    expect(hook.result.current.filters).toEqual(BASE_DEFAULTS);
    expect(location()).toBe("/jobs");
  });

  it("debounces search text before it reaches the URL", () => {
    vi.useFakeTimers();
    const { hook } = setup();
    act(() => hook.result.current.setSearch("next"));
    expect(hook.result.current.filters.q).toBe("");
    act(() => { vi.advanceTimersByTime(300); });
    expect(hook.result.current.filters.q).toBe("next");
    vi.useRealTimers();
  });
});

function LocationSpy({ onChange }: { onChange: (path: string) => void }) {
  const l = useLocation();
  onChange(l.pathname + l.search);
  return null;
}
