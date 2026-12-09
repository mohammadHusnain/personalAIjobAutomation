import clsx from "clsx";
import { AlertTriangle, CheckCircle2, CircleDashed, Loader2, RefreshCw } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../../api";
import { Button, Tooltip } from "../../components/ui";
import { useApp } from "../../context";
import { formatClock, relativeTime } from "../../lib/format";
import type { RefreshStatus } from "../../types";

interface RefreshValue {
  status: RefreshStatus | null;
  refreshing: boolean;
  scheduledRunning: boolean;
  start: () => Promise<void>;
}

const RefreshContext = createContext<RefreshValue | null>(null);

/**
 * One poller for the whole app: every 30 s normally, every 3 s while a refresh (manual or
 * scheduled) runs, paused while the tab is hidden. When a run finishes, all lists reload.
 */
export function RefreshProvider({ children }: { children: ReactNode }) {
  const { runningTask, startTask, bumpData } = useApp();
  const [status, setStatus] = useState<RefreshStatus | null>(null);
  const wasRunning = useRef(false);
  const lastRunId = useRef<number | null>(null);

  const load = useCallback(async () => {
    try {
      const next = await api.get<RefreshStatus>("/refresh/status");
      // Reload lists whenever a refresh has finished since the last check - including one that
      // started and ended between two checks (e.g. a quick scheduled run from Task Scheduler).
      const finishedId = next.last_run?.id ?? null;
      const newRunFinished = lastRunId.current !== null && finishedId !== null && finishedId !== lastRunId.current;
      if ((wasRunning.current && !next.running) || newRunFinished) bumpData();
      wasRunning.current = Boolean(next.running);
      lastRunId.current = finishedId;
      setStatus(next);
    } catch {
      /* server briefly unavailable; next poll retries */
    }
  }, [bumpData]);

  useEffect(() => {
    void load();
  }, [load]);

  const refreshing = runningTask === "refresh" || Boolean(status?.running);
  useEffect(() => {
    // No polling while the tab is hidden; catch up as soon as it is visible again.
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, refreshing ? 3000 : 30_000);
    const onVisible = () => { if (document.visibilityState === "visible") void load(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [refreshing, load]);

  const start = useCallback(async () => {
    await startTask("/refresh");
    await load();
  }, [startTask, load]);

  return (
    <RefreshContext.Provider value={{ status, refreshing, scheduledRunning: status?.running?.trigger === "scheduled", start }}>
      {children}
    </RefreshContext.Provider>
  );
}

export function useRefresh(): RefreshValue {
  const ctx = useContext(RefreshContext);
  if (!ctx) throw new Error("useRefresh outside RefreshProvider");
  return ctx;
}

const RESULT = {
  success: { label: "OK", tone: "text-success", icon: CheckCircle2 },
  partial: { label: "Partly OK", tone: "text-warning", icon: AlertTriangle },
  failed: { label: "Failed", tone: "text-danger", icon: AlertTriangle },
  interrupted: { label: "Interrupted", tone: "text-danger", icon: AlertTriangle },
} as const;

/** Compact status: icon + words, so the state never depends on color alone. */
export function RefreshStatusLine({ className }: { className?: string }) {
  const { status, refreshing, scheduledRunning } = useRefresh();
  if (refreshing) {
    return (
      <span className={clsx("inline-flex items-center gap-1.5 text-fg-muted", className)} role="status">
        <Loader2 className="size-3.5 animate-spin" aria-hidden />
        {scheduledRunning ? "Scheduled refresh running…" : "Refreshing… about 1–3 min"}
      </span>
    );
  }
  const last = status?.last_run;
  if (!last) {
    return (
      <span className={clsx("inline-flex items-center gap-1.5 text-fg-subtle", className)}>
        <CircleDashed className="size-3.5" aria-hidden /> Not refreshed yet
      </span>
    );
  }
  const r = RESULT[last.status as keyof typeof RESULT] ?? RESULT.success;
  const Icon = r.icon;
  return (
    <span className={clsx("inline-flex items-center gap-1.5 text-fg-muted", className)}>
      <Icon className={clsx("size-3.5", r.tone)} aria-hidden />
      <span>
        <span className={r.tone}>{r.label}</span> · {relativeTime(last.finished_at)}
        {last.summary?.new ? ` · ${last.summary.new} new` : ""}
      </span>
    </span>
  );
}

export function RefreshButton({ compact = false }: { compact?: boolean }) {
  const { runningTask } = useApp();
  const { status, refreshing, scheduledRunning, start } = useRefresh();
  const tip = status
    ? `Last success: ${status.last_success_at ? relativeTime(status.last_success_at) : "never"} · ` +
      `next automatic: ${formatClock(status.next_run_at)} (every ${status.interval_hours} h, ${status.timezone})` +
      (status.stale ? " · No successful refresh recently" : "")
    : "Fetch new jobs from every source";
  return (
    <Tooltip content={tip}>
      <Button
        variant={compact ? "secondary" : "primary"}
        size="sm"
        onClick={() => void start()}
        disabled={refreshing || runningTask !== null}
        loading={refreshing}
        icon={<RefreshCw className="size-3.5" aria-hidden />}
        aria-label={compact ? (refreshing ? "Refreshing jobs" : "Refresh jobs") : undefined}
      >
        {compact ? null : refreshing ? (scheduledRunning ? "Scheduled refresh…" : "Refreshing…") : "Refresh jobs"}
      </Button>
    </Tooltip>
  );
}
