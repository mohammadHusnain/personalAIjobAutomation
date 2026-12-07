import { act, render, screen } from "@testing-library/react";
import { Suspense, useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { RouteErrorBoundary } from "../components/RouteErrorBoundary";
import { lazyPage } from "./lazyPage";

describe("lazyPage", () => {
  it("after preload, renders at once without a loading fallback", async () => {
    const Page = lazyPage(async () => ({ default: () => <h1>Loaded page</h1> }));
    await Page.preload();
    render(<Suspense fallback={<p>loading…</p>}><Page /></Suspense>);
    expect(screen.getByRole("heading", { name: "Loaded page" })).toBeInTheDocument();
    expect(screen.queryByText("loading…")).toBeNull();
  });

  it("without preload, shows the fallback and then the page", async () => {
    const Page = lazyPage(async () => ({ default: () => <h1>Late page</h1> }));
    render(<Suspense fallback={<p>loading…</p>}><Page /></Suspense>);
    expect(screen.getByText("loading…")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Late page" })).toBeInTheDocument();
  });

  it("keeps the page's state when the parent re-renders after loading (no remount)", async () => {
    function Counter() {
      const [n, setN] = useState(0);
      return <button onClick={() => setN(n + 1)}>count {n}</button>;
    }
    const Page = lazyPage(async () => ({ default: Counter }));
    function Parent() {
      const [, force] = useState(0);
      return <><button onClick={() => force((x) => x + 1)}>rerender</button><Suspense fallback={null}><Page /></Suspense></>;
    }
    render(<Parent />);
    const counter = await screen.findByRole("button", { name: "count 0" });
    act(() => counter.click());
    act(() => screen.getByRole("button", { name: "rerender" }).click());
    expect(screen.getByRole("button", { name: "count 1" })).toBeInTheDocument();
  });

  it("downloads once however often it is preloaded, and retries after a failure", async () => {
    const factory = vi.fn()
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValue({ default: () => <p>ok</p> });
    const Page = lazyPage(factory);
    await expect(Page.preload()).rejects.toThrow("offline");
    await Promise.all([Page.preload(), Page.preload(), Page.preload()]);
    expect(factory).toHaveBeenCalledTimes(2);
  });
});

describe("RouteErrorBoundary", () => {
  it("shows a reload screen when a page's code can't be loaded, keeping the rest of the app", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    function Broken(): never {
      throw new TypeError("Failed to fetch dynamically imported module: /assets/Jobs-old.js");
    }
    render(<div><nav>Sidebar</nav><RouteErrorBoundary resetKey="/jobs"><Broken /></RouteErrorBoundary></div>);
    expect(screen.getByRole("alert")).toHaveTextContent("This page couldn't be loaded");
    expect(screen.getByRole("button", { name: "Reload the app" })).toBeInTheDocument();
    expect(screen.getByText("Sidebar")).toBeInTheDocument();
  });
});
