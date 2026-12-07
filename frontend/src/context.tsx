import clsx from "clsx";
import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import { AnimatePresence, m as motion } from "motion/react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, errorMessage, isAbort } from "./api";
import type { TaskMap, TaskState } from "./types";

type ToastKind = "success" | "error" | "info";
interface Toast {
  id: number;
  kind: ToastKind;
  text: string;
}

interface AppContextValue {
  notify: (text: string, kind?: ToastKind) => void;
  tasks: TaskMap;
  runningTask: string | null;
  startTask: (endpoint: string) => Promise<void>;
  dataVersion: number;
  bumpData: () => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function useApp(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp outside provider");
  return ctx;
}

function describeDone(task: TaskState): string {
  const r = task.result ?? {};
  if (task.name === "refresh") {
    if (r.status === "busy") return "A scheduled refresh was already running — results will appear when it finishes";
    const s = (r.summary ?? {}) as { new?: number; updated?: number; filtered?: number; failed_sources?: string[] };
    const failed = s.failed_sources?.length ?? 0;
    const head = r.status === "failed" ? "Refresh failed" : r.status === "partial" ? "Refresh partly succeeded" : "Refresh finished";
    return `${head}: ${s.new ?? 0} new, ${s.updated ?? 0} updated, ${s.filtered ?? 0} filtered out` +
      (failed ? ` · ${failed} source(s) failed: ${s.failed_sources!.join(", ")}` : "");
  }
  if (task.name === "sources_test") return "Source check finished";
  return `${task.name} finished`;
}

const TOAST_ICON = { success: CheckCircle2, error: AlertTriangle, info: Info };

export function AppProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [tasks, setTasks] = useState<TaskMap>({});
  const [dataVersion, setDataVersion] = useState(0);
  const nextId = useRef(1);
  const previous = useRef<TaskMap>({});

  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);

  const notify = useCallback((text: string, kind: ToastKind = "success") => {
    const id = nextId.current++;
    setToasts((t) => [...t.slice(-3), { id, kind, text }]);
    setTimeout(() => dismiss(id), kind === "error" ? 8000 : 5000);
  }, [dismiss]);

  // Every mounted list refetches; cached data stays on screen meanwhile (no loading flash).
  const bumpData = useCallback(() => setDataVersion((v) => v + 1), []);

  const runningTask = Object.values(tasks).find((t) => t.status === "running")?.name ?? null;

  const refreshTasks = useCallback(async () => {
    try {
      const next = await api.get<TaskMap>("/tasks");
      for (const [name, task] of Object.entries(next)) {
        const before = previous.current[name];
        if (before?.status === "running" && task.status !== "running") {
          const res = task.result ?? {};
          if (task.status === "done") notify(describeDone(task), res.status === "failed" ? "error" : "success");
          else notify(`${name} failed: ${task.error}`, "error");
          setDataVersion((v) => v + 1);
        }
      }
      previous.current = next;
      setTasks(next);
    } catch {
      /* server briefly unavailable; next poll retries */
    }
  }, [notify]);

  useEffect(() => {
    void refreshTasks();
  }, [refreshTasks]);

  useEffect(() => {
    if (!runningTask) return;
    const timer = setInterval(() => void refreshTasks(), 2000);
    return () => clearInterval(timer);
  }, [runningTask, refreshTasks]);

  const startTask = useCallback(async (endpoint: string) => {
    try {
      const next = await api.post<TaskMap>(endpoint);
      previous.current = next;
      setTasks(next);
    } catch (err) {
      notify(errorMessage(err), "error");
    }
  }, [notify]);

  return (
    <AppContext.Provider value={{ notify, tasks, runningTask, startTask, dataVersion, bumpData }}>
      {children}
      <div
        aria-live="polite"
        aria-relevant="additions"
        className="pointer-events-none fixed inset-x-4 bottom-4 z-[70] flex flex-col items-end gap-2 sm:left-auto sm:right-5 sm:w-full sm:max-w-sm"
      >
        <AnimatePresence initial={false}>
          {toasts.map((t) => {
            const Icon = TOAST_ICON[t.kind];
            return (
              <motion.div
                key={t.id}
                layout
                role={t.kind === "error" ? "alert" : "status"}
                initial={{ opacity: 0, y: 12, scale: 0.98 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, x: 24, transition: { duration: 0.15 } }}
                transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
                className="pointer-events-auto flex w-full items-start gap-3 rounded-card border border-border bg-elevated px-4 py-3 text-sm text-fg shadow-raised"
              >
                <Icon
                  aria-hidden
                  className={clsx("mt-0.5 size-4 shrink-0", t.kind === "error" ? "text-danger" : t.kind === "info" ? "text-info" : "text-success")}
                />
                <span className="flex-1">{t.text}</span>
                <button
                  aria-label="Dismiss notification"
                  className="focus-ring rounded text-fg-subtle transition-colors hover:text-fg"
                  onClick={() => dismiss(t.id)}
                >
                  <X className="size-4" />
                </button>
              </motion.div>
            );
          })}
        </AnimatePresence>
      </div>
    </AppContext.Provider>
  );
}

// ---------------------------------------------------------------------------------- data fetching
// One small cache per path (stale-while-revalidate) and shared in-flight requests, so two
// components asking for the same path make one request, and returning to a page shows its last
// data instantly while it is fetched again. Every mount revalidates, so cached data is only ever
// shown for the moment the fresh response takes; visits and saves patch cached copies directly
// (patchCachedJobs) so a stale "View job" / unsaved state never flashes.

const CACHE_MAX = 80;
const cache = new Map<string, unknown>();

function cacheSet(path: string, value: unknown) {
  cache.delete(path);            // re-insert = most recently used
  cache.set(path, value);
  if (cache.size > CACHE_MAX) cache.delete(cache.keys().next().value!);
}

/** Apply a change to one job in every cached response that contains it. */
export function patchCachedJobs(jobId: string, patch: Record<string, unknown>) {
  const patchItems = (items: unknown) =>
    Array.isArray(items)
      ? items.map((i) => (i && typeof i === "object" && (i as { job_id?: string }).job_id === jobId ? { ...i, ...patch } : i))
      : items;
  for (const [path, value] of cache) {
    if (!value || typeof value !== "object") continue;
    const v = value as Record<string, unknown>;
    let next: Record<string, unknown> | null = null;
    if (Array.isArray(v.items)) next = { ...v, items: patchItems(v.items) };
    if (Array.isArray(v.recent_jobs)) next = { ...(next ?? v), recent_jobs: patchItems(v.recent_jobs) };
    if (v.job && typeof v.job === "object" && (v.job as { job_id?: string }).job_id === jobId) {
      const visitKeys = ["visited", "visit_count", "first_visited_at", "last_visited_at"];
      const visit = Object.fromEntries(Object.entries(patch).filter(([k]) => visitKeys.includes(k)));
      next = {
        ...(next ?? v),
        ...(Object.keys(visit).length ? { visit: { ...(v.visit as object), ...visit } } : {}),
        ...("saved" in patch ? { saved_at: patch.saved ? (patch.saved_at as string) ?? "" : "" } : {}),
      };
    }
    if (next) cache.set(path, next);
  }
}

/** Fetch a path into the cache ahead of time (e.g. a job's page when its card is hovered). */
export function prefetchApi(path: string) {
  if (cache.has(path) || inflight.has(path)) return;
  const { promise, release } = fetchShared(path);
  promise.catch(() => undefined).finally(release);
}
const inflight = new Map<string, { promise: Promise<unknown>; controller: AbortController; users: number }>();

function fetchShared<T>(path: string): { promise: Promise<T>; release: () => void } {
  let entry = inflight.get(path);
  if (!entry) {
    const controller = new AbortController();
    const promise = api.get<T>(path, controller.signal).then((d) => {
      cacheSet(path, d);
      return d;
    });
    const created = { promise: promise as Promise<unknown>, controller, users: 0 };
    promise.finally(() => {
      if (inflight.get(path) === created) inflight.delete(path);
    }).catch(() => undefined);
    inflight.set(path, created);
    entry = created;
  }
  entry.users += 1;
  const current = entry;
  let released = false;
  return {
    promise: current.promise as Promise<T>,
    release: () => {
      if (released) return;
      released = true;
      current.users -= 1;
      if (current.users <= 0 && inflight.get(path) === current) {
        current.controller.abort();      // nobody wants this response any more
        inflight.delete(path);
      }
    },
  };
}

export function useApi<T>(path: string | null) {
  const { dataVersion } = useApp();
  const [data, setData] = useState<T | null>(() => (path && cache.has(path) ? (cache.get(path) as T) : null));
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!path) return;
    if (cache.has(path)) setData(cache.get(path) as T);   // show last known data at once
    let cancelled = false;
    setLoading(true);
    const { promise, release } = fetchShared<T>(path);
    promise
      .then((d) => {
        if (!cancelled) {
          setData(d);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled && !isAbort(err)) setError(errorMessage(err));
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
      release();
    };
  }, [path, dataVersion, reloadKey]);

  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  return { data, setData, error, loading, reload };
}
