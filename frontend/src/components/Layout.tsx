import clsx from "clsx";
import {
  Briefcase, Building2, ClipboardCheck, FileBarChart, LayoutDashboard, Loader2, Menu, Radar,
  RefreshCw, Sparkles, X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import { api } from "../api";
import { useApp } from "../context";
import type { RefreshStatus } from "../types";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/jobs", label: "Jobs", icon: Briefcase },
  { to: "/scoring", label: "Scoring", icon: Sparkles },
  { to: "/applications", label: "Applications", icon: ClipboardCheck },
  { to: "/companies", label: "Companies", icon: Building2 },
  { to: "/sources", label: "Sources", icon: Radar },
  { to: "/reports", label: "Reports", icon: FileBarChart },
];

const RESULT_STYLE: Record<string, string> = {
  success: "text-emerald-400",
  partial: "text-amber-400",
  failed: "text-rose-400",
  interrupted: "text-rose-400",
};

function RefreshButton() {
  const { runningTask, startTask, bumpData, dataVersion } = useApp();
  const [status, setStatus] = useState<RefreshStatus | null>(null);
  const wasRunning = useRef(false);

  const load = useCallback(async () => {
    try {
      const next = await api.get<RefreshStatus>("/refresh/status");
      // A refresh (manual or scheduled) just finished: reload the lists everywhere.
      if (wasRunning.current && !next.running) bumpData();
      wasRunning.current = Boolean(next.running);
      setStatus(next);
    } catch {
      /* server briefly unavailable; next poll retries */
    }
  }, [bumpData]);

  useEffect(() => {
    void load();
  }, [load, dataVersion]);

  const refreshing = runningTask === "refresh" || Boolean(status?.running);
  useEffect(() => {
    const timer = setInterval(() => void load(), refreshing ? 3000 : 60_000);
    return () => clearInterval(timer);
  }, [refreshing, load]);

  const last = status?.last_run;
  const scheduledRunning = status?.running?.trigger === "scheduled";
  return (
    <div className="rounded-xl bg-slate-800/60 p-3">
      <button
        onClick={() => void startTask("/refresh").then(load)}
        disabled={refreshing || runningTask !== null}
        className="focus-ring flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-500 px-3 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-indigo-400 disabled:cursor-not-allowed disabled:bg-slate-600"
      >
        {refreshing ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw className="size-4" />}
        {refreshing ? (scheduledRunning ? "Scheduled refresh…" : "Refreshing…") : "Refresh jobs"}
      </button>
      <div className="mt-2 space-y-0.5 text-center text-[11px] leading-snug text-slate-400">
        {refreshing ? (
          <p>Checking job sites politely — about 1–3 minutes.</p>
        ) : last ? (
          <p>
            Last: {relativeTime(last.finished_at)} ·{" "}
            <span className={RESULT_STYLE[last.status] ?? ""}>
              {last.status === "partial" ? "partly OK" : last.status}
            </span>
            {last.summary?.new ? ` · ${last.summary.new} new` : ""}
          </p>
        ) : (
          <p>Not refreshed yet</p>
        )}
        {status && !refreshing && (
          <p title={`Every ${status.interval_hours} h (${status.timezone}), when the scheduled task is installed`}>
            Next auto: {formatClock(status.next_run_at)}
          </p>
        )}
        {status?.stale && !refreshing && last && (
          <p className="text-amber-400">No successful refresh in the last {status.interval_hours}+ hours</p>
        )}
      </div>
    </div>
  );
}

function relativeTime(iso: string): string {
  if (!iso) return "—";
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  const hours = Math.round(mins / 60);
  return hours < 48 ? `${hours} h ago` : `${Math.round(hours / 24)} days ago`;
}

function formatClock(iso: string): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col bg-slate-900 px-3 py-5">
      <div className="mb-8 flex items-center gap-2.5 px-2">
        <div className="flex size-9 items-center justify-center rounded-lg bg-indigo-500">
          <Briefcase className="size-5 text-white" />
        </div>
        <div>
          <p className="text-sm font-semibold text-white">Job Search</p>
          <p className="text-xs text-slate-400">Personal assistant</p>
        </div>
      </div>
      <nav className="flex-1 space-y-1">
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) =>
              clsx(
                "focus-ring flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                isActive ? "bg-slate-800 text-white" : "text-slate-300 hover:bg-slate-800/60 hover:text-white",
              )
            }
          >
            <Icon className="size-4.5 shrink-0" />
            {label}
          </NavLink>
        ))}
      </nav>
      <RefreshButton />
      <p className="mt-4 px-2 text-[11px] leading-snug text-slate-500">
        Runs only on this computer. Nothing is ever submitted or sent for you.
      </p>
    </div>
  );
}

export function Layout() {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex h-full">
      <aside className="hidden w-60 shrink-0 lg:block">
        <div className="fixed inset-y-0 w-60">
          <Sidebar />
        </div>
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/50" onClick={() => setOpen(false)} />
          <div className="relative h-full w-64">
            <Sidebar onNavigate={() => setOpen(false)} />
            <button
              aria-label="Close menu"
              onClick={() => setOpen(false)}
              className="absolute right-2 top-5 rounded p-1 text-slate-300 hover:text-white"
            >
              <X className="size-5" />
            </button>
          </div>
        </div>
      )}

      <div className="min-w-0 flex-1">
        <div className="sticky top-0 z-30 flex items-center gap-3 border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur lg:hidden">
          <button aria-label="Open menu" onClick={() => setOpen(true)} className="focus-ring rounded p-1 text-slate-600">
            <Menu className="size-5" />
          </button>
          <span className="text-sm font-semibold text-slate-900">Job Search</span>
        </div>
        <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
