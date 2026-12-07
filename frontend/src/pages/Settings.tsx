import clsx from "clsx";
import { AlertTriangle, CheckCircle2, ChevronDown, CircleDashed, FileCog, History, XCircle } from "lucide-react";
import { AnimatePresence, m as motion } from "motion/react";
import { useState } from "react";
import {
  Badge, Card, DetailList, EmptyState, ErrorState, PageHeader, PageSkeleton, Skeleton,
} from "../components/ui";
import { useApi } from "../context";
import { LOCATION_CLASS_LABELS, ROLE_FAMILY_LABELS, formatDateTime, formatDuration } from "../lib/format";
import type { RefreshRunItem, SettingsResponse } from "../types";

const RUN_STATUS: Record<string, { label: string; tone: "success" | "warning" | "danger" | "neutral"; icon: typeof CheckCircle2 }> = {
  success: { label: "OK", tone: "success", icon: CheckCircle2 },
  partial: { label: "Partly OK", tone: "warning", icon: AlertTriangle },
  failed: { label: "Failed", tone: "danger", icon: XCircle },
  interrupted: { label: "Interrupted", tone: "danger", icon: XCircle },
  running: { label: "Running", tone: "neutral", icon: CircleDashed },
};

function RunRow({ run }: { run: RefreshRunItem }) {
  const [open, setOpen] = useState(false);
  const st = RUN_STATUS[run.status] ?? RUN_STATUS.running;
  const s = run.summary;
  const rules = Object.entries(s.filtered_by_rule ?? {});
  const perSource = Object.entries(s.source_counts ?? {});
  return (
    <li className="border-b border-border last:border-0">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="focus-ring grid w-full grid-cols-[1fr_auto] items-center gap-3 px-5 py-3 text-left text-sm transition-colors hover:bg-subtle sm:grid-cols-[10rem_7rem_1fr_5rem_auto]"
      >
        <span className="text-fg">{formatDateTime(run.started_at)}</span>
        <span className="justify-self-end sm:justify-self-start"><Badge tone={st.tone} icon={st.icon}>{st.label}</Badge></span>
        <span className="col-span-2 text-xs text-fg-muted sm:col-span-1 sm:text-[13px]">
          {s.new ?? 0} new · {s.updated ?? 0} updated · {s.filtered ?? 0} filtered out
          {(s.failed_sources?.length ?? 0) > 0 && <span className="text-danger"> · {s.failed_sources!.length} source(s) failed</span>}
        </span>
        <span className="hidden text-xs tabular-nums text-fg-subtle sm:block">{formatDuration(run.duration_seconds)}</span>
        <ChevronDown className={clsx("hidden size-4 text-fg-subtle transition-transform sm:block", open && "rotate-180")} aria-hidden />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.18 }}
            className="overflow-hidden"
          >
            <div className="grid grid-cols-1 gap-4 bg-subtle/60 px-5 py-4 text-xs sm:grid-cols-3">
              <DetailList
                columns={1}
                items={[
                  ["Started by", run.trigger],
                  ["Fetched", String(s.fetched ?? 0)],
                  ["Unchanged", String(s.unchanged ?? 0)],
                  ["Duration", formatDuration(run.duration_seconds)],
                ]}
              />
              <div>
                <p className="mb-1.5 text-fg-subtle">Listings per source</p>
                {perSource.length ? (
                  <ul className="space-y-0.5">{perSource.map(([k, v]) => <li key={k} className="flex justify-between gap-3"><span className="text-fg-muted">{k}</span><span className="tabular-nums text-fg">{v}</span></li>)}</ul>
                ) : <p className="text-fg-subtle">—</p>}
              </div>
              <div>
                <p className="mb-1.5 text-fg-subtle">Filtered out by rule</p>
                {rules.length ? (
                  <ul className="space-y-0.5">{rules.map(([k, v]) => <li key={k} className="flex justify-between gap-3"><span className="text-fg-muted">{k}</span><span className="tabular-nums text-fg">{v}</span></li>)}</ul>
                ) : <p className="text-fg-subtle">—</p>}
              </div>
              {((s.failed_sources?.length ?? 0) > 0 || run.error || (s.errors?.length ?? 0) > 0) && (
                <div className="sm:col-span-3">
                  <p className="mb-1 text-danger">Problems</p>
                  <ul className="list-disc space-y-0.5 pl-5 text-fg-muted">
                    {run.error && <li>{run.error}</li>}
                    {(s.errors ?? []).slice(0, 8).map((e) => <li key={e}>{e}</li>)}
                  </ul>
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </li>
  );
}

export default function Settings() {
  const { data, error, loading, reload } = useApi<SettingsResponse>("/settings");
  const runs = useApi<{ items: RefreshRunItem[] }>("/refresh/runs?limit=30");

  if (loading && !data) return <PageSkeleton />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;
  if (!data) return null;
  const { rules, refresh, schedule } = data;

  return (
    <>
      <PageHeader
        title="Settings"
        subtitle="Your search rules and refresh schedule. They are read-only here on purpose: the strict filters can only be changed in the config files, never from the browser."
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Search rules" description="Applied to every job before it is stored or listed">
          <DetailList
            items={[
              ["Roles", rules.roles.map((r) => ROLE_FAMILY_LABELS[r] ?? r).join(", ")],
              ["Locations", rules.locations.map((l) => LOCATION_CLASS_LABELS[l] ?? l).join(", ")],
              ["Experience", `At most ${rules.experience_months_max / 12} years asked`],
              ["Posting date", `Within the last ${rules.max_age_days} days`],
              ["Onsite city", rules.onsite_city || "—"],
              ["Strict mode", rules.strict_eligibility ? "On" : "Off"],
            ]}
          />
          {rules.search_roles.length > 0 && (
            <div className="mt-4">
              <p className="mb-1.5 text-xs text-fg-subtle">Search terms used for manual search links</p>
              <div className="flex flex-wrap gap-1.5">{rules.search_roles.map((r) => <Badge key={r}>{r}</Badge>)}</div>
            </div>
          )}
          <p className="mt-4 flex items-center gap-1.5 text-xs text-fg-subtle">
            <FileCog className="size-3.5" aria-hidden /> Edit in <code className="rounded bg-subtle px-1">config/settings.yaml</code>
          </p>
        </Card>

        <Card title="Automatic refresh" description="Windows Task Scheduler runs a refresh while you are logged in">
          <DetailList
            items={[
              ["Scheduled task", schedule.installed
                ? <Badge tone="success" icon={CheckCircle2}>Installed · {schedule.status || "Ready"}</Badge>
                : <Badge tone="warning" icon={AlertTriangle}>Not installed</Badge>],
              ["Every", refresh.interval_hours ? `${refresh.interval_hours} hours` : "—"],
              ["Timezone", refresh.timezone ?? "—"],
              ["Next run", schedule.installed ? schedule.next_run || "—" : "—"],
              ["Last run", schedule.installed && schedule.last_run && !schedule.last_run.startsWith("11/30/1999") ? schedule.last_run : "Not yet"],
              ["Default Discover window", refresh.default_window_days === 1 ? "Last 24 hours" : `${refresh.default_window_days} days`],
            ]}
          />
          {!schedule.installed && (
            <p className="mt-4 text-xs text-fg-muted">
              Turn it on with <code className="rounded bg-subtle px-1">python -m jobsearch schedule install</code>.
            </p>
          )}
        </Card>
      </div>

      <Card
        className="mt-6"
        title={<span className="inline-flex items-center gap-1.5"><History className="size-4 text-fg-subtle" aria-hidden /> Refresh history</span>}
        description="Every refresh, scheduled or manual. Select a run for per-source details."
        padded={false}
      >
        {runs.error && !runs.data ? (
          <div className="p-5"><ErrorState message={runs.error} onRetry={runs.reload} /></div>
        ) : !runs.data ? (
          <div className="space-y-3 p-5">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-5" />)}</div>
        ) : runs.data.items.length === 0 ? (
          <EmptyState icon={<History />} title="No refreshes yet">Refresh jobs from the header to run the first one.</EmptyState>
        ) : (
          <>
            <div className="hidden grid-cols-[10rem_7rem_1fr_5rem_auto] gap-3 border-b border-border px-5 py-2 text-[11px] font-semibold uppercase tracking-wider text-fg-subtle sm:grid">
              <span>Started</span><span>Result</span><span>Changes</span><span>Took</span><span className="w-4" />
            </div>
            <ul>{runs.data.items.map((r) => <RunRow key={r.id} run={r} />)}</ul>
          </>
        )}
      </Card>

      <Card className="mt-6" title="Sources" description="Enable or disable in config/sources.yaml">
        <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {data.sources.map((s) => (
            <li key={s.name} className="flex items-center justify-between gap-3 rounded-control border border-border px-3 py-2 text-sm">
              <span className="min-w-0">
                <span className="block truncate font-medium text-fg">{s.display_name}</span>
                <span className="block text-xs text-fg-subtle">{s.access_method.replace(/_/g, " ")}</span>
              </span>
              {s.enabled ? <Badge tone="success">On</Badge> : <Badge>Off</Badge>}
            </li>
          ))}
        </ul>
      </Card>
    </>
  );
}
