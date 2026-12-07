import clsx from "clsx";
import { CheckCircle2, AlertTriangle, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, errorMessage } from "./api";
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

export function AppProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [tasks, setTasks] = useState<TaskMap>({});
  const [dataVersion, setDataVersion] = useState(0);
  const nextId = useRef(1);
  const previous = useRef<TaskMap>({});

  const notify = useCallback((text: string, kind: ToastKind = "success") => {
    const id = nextId.current++;
    setToasts((t) => [...t, { id, kind, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 8000 : 5000);
  }, []);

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
      <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-full max-w-sm flex-col gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            role="status"
            className={clsx(
              "pointer-events-auto flex items-start gap-3 rounded-lg px-4 py-3 text-sm shadow-lg ring-1",
              t.kind === "error" ? "bg-rose-50 text-rose-800 ring-rose-200" : "bg-white text-slate-800 ring-slate-200",
            )}
          >
            {t.kind === "error" ? (
              <AlertTriangle className="mt-0.5 size-4 shrink-0 text-rose-500" />
            ) : (
              <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-500" />
            )}
            <span className="flex-1">{t.text}</span>
            <button
              aria-label="Dismiss"
              className="text-slate-400 hover:text-slate-600"
              onClick={() => setToasts((all) => all.filter((x) => x.id !== t.id))}
            >
              <X className="size-4" />
            </button>
          </div>
        ))}
      </div>
    </AppContext.Provider>
  );
}

export function useApi<T>(path: string | null) {
  const { dataVersion } = useApp();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!path) return;
    let cancelled = false;
    setLoading(true);
    api
      .get<T>(path)
      .then((d) => {
        if (!cancelled) {
          setData(d);
          setError(null);
        }
      })
      .catch((err) => !cancelled && setError(errorMessage(err)))
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [path, dataVersion, reloadKey]);

  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  return { data, setData, error, loading, reload };
}
