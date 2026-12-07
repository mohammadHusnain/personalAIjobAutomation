import { lazyPage } from "./lazyPage";

// Every page is its own chunk: the first load only fetches the shell and the page you open.
export const Pages = {
  Dashboard: lazyPage(() => import("../pages/Dashboard")),
  Jobs: lazyPage(() => import("../pages/Jobs")),
  JobDetail: lazyPage(() => import("../pages/JobDetail")),
  Saved: lazyPage(() => import("../pages/Saved")),
  Visited: lazyPage(() => import("../pages/Visited")),
  Scoring: lazyPage(() => import("../pages/Scoring")),
  Applications: lazyPage(() => import("../pages/Applications")),
  Companies: lazyPage(() => import("../pages/Companies")),
  Sources: lazyPage(() => import("../pages/Sources")),
  Settings: lazyPage(() => import("../pages/Settings")),
  Reports: lazyPage(() => import("../pages/Reports")),
  NotFound: lazyPage(() => import("../pages/NotFound")),
};

/** Page code to fetch for a sidebar link (used on hover / focus). */
export const PRELOAD_BY_PATH: Record<string, () => Promise<unknown>> = {
  "/": Pages.Dashboard.preload,
  "/jobs": Pages.Jobs.preload,
  "/saved": Pages.Saved.preload,
  "/visited": Pages.Visited.preload,
  "/matches": Pages.Scoring.preload,
  "/applications": Pages.Applications.preload,
  "/companies": Pages.Companies.preload,
  "/sources": Pages.Sources.preload,
  "/settings": Pages.Settings.preload,
  "/reports": Pages.Reports.preload,
};

/**
 * Background preload of the pages you are most likely to open next, without competing with the
 * page you are looking at: it starts only after the window has loaded and the browser is idle
 * (at least 2 s after load), and fetches one page at a time. Hovering or focusing a sidebar link
 * fetches that page at once. Reports (Markdown renderer, ~50 KB gzipped) is never preloaded.
 */
export function preloadLikelyPages() {
  // Most likely first; every page is a few KB and they arrive one at a time, so the whole queue is cheap.
  const queue = [Pages.Jobs, Pages.JobDetail, Pages.Dashboard, Pages.Saved, Pages.Visited, Pages.Applications,
    Pages.Scoring, Pages.Companies, Pages.Settings, Pages.Sources];
  let cancelled = false;
  const next = () => {
    const page = queue.shift();
    if (!page || cancelled) return;
    page.preload().catch(() => undefined).finally(() => idle(next));
  };
  const w = window as Window & { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number };
  const idle = (cb: () => void) => (w.requestIdleCallback ? w.requestIdleCallback(cb, { timeout: 1000 }) : setTimeout(cb, 300));
  const start = () => setTimeout(() => idle(next), 2000);
  if (document.readyState === "complete") start();
  else window.addEventListener("load", start, { once: true });
  return () => { cancelled = true; };
}
