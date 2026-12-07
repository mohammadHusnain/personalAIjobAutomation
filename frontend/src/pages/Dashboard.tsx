import { ArrowRight, Briefcase, CheckCircle2, Clock, Inbox, Send, Sparkles, Star, UserCheck } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { BandBadge, Card, EmptyState, ErrorBox, PageHeader, ScoreBadge, Spinner, StatusBadge } from "../components/ui";
import { useApi } from "../context";
import { LOCATION_CLASS_LABELS, formatDateTime, relativeDate } from "../lib/format";
import type { Summary } from "../types";

function Kpi({ label, value, icon, to, tone = "slate" }: {
  label: string;
  value: number;
  icon: ReactNode;
  to: string;
  tone?: "slate" | "indigo" | "emerald" | "amber" | "orange" | "violet";
}) {
  const tones = {
    slate: "bg-slate-100 text-slate-600",
    indigo: "bg-indigo-50 text-indigo-600",
    emerald: "bg-emerald-50 text-emerald-600",
    amber: "bg-amber-50 text-amber-600",
    orange: "bg-orange-50 text-orange-600",
    violet: "bg-violet-50 text-violet-600",
  };
  return (
    <Link
      to={to}
      className="focus-ring group rounded-xl bg-white p-4 shadow-sm ring-1 ring-slate-200 transition hover:shadow-md hover:ring-slate-300"
    >
      <div className="flex items-center justify-between">
        <span className={`flex size-9 items-center justify-center rounded-lg ${tones[tone]}`}>{icon}</span>
        <ArrowRight className="size-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-slate-500" />
      </div>
      <p className="mt-3 text-2xl font-semibold tabular-nums text-slate-900">{value}</p>
      <p className="text-xs font-medium text-slate-500">{label}</p>
    </Link>
  );
}

function TopList({ items }: { items: Summary["top"] }) {
  if (items.length === 0) return null;
  return (
    <ul className="divide-y divide-slate-100">
      {items.map((j) => (
        <li key={j.job_id}>
          <Link to={`/jobs/${j.job_id}`} className="flex items-center gap-4 px-5 py-3 hover:bg-slate-50">
            <ScoreBadge score={j.score} />
            <div className="min-w-0 flex-1">
              <p className="flex items-center gap-1.5 truncate font-medium text-slate-900">
                <span className="truncate">{j.title}</span>
                {j.visited && (
                  <span title="You opened this posting" className="inline-flex shrink-0 items-center gap-0.5 text-[11px] font-medium text-slate-400">
                    <CheckCircle2 className="size-3.5" aria-hidden /> Visited
                  </span>
                )}
              </p>
              <p className="truncate text-sm text-slate-500">
                {j.company} · {LOCATION_CLASS_LABELS[j.location_class] ?? (j.location || "—")}
              </p>
            </div>
            <div className="hidden flex-col items-end gap-1 sm:flex">
              <BandBadge band={j.band} />
              <StatusBadge status={j.status} />
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function PipelineBar({ label, count, max, muted = false }: { label: string; count: number; max: number; muted?: boolean }) {
  return (
    <>
      <div className="mb-1 flex justify-between text-xs">
        <span className={muted ? "font-medium text-slate-400" : "font-medium text-slate-700 group-hover:text-indigo-700"}>{label}</span>
        <span className="tabular-nums text-slate-500">{count}</span>
      </div>
      <div className="h-1.5 rounded-full bg-slate-100">
        <div className={muted ? "h-1.5 rounded-full bg-slate-300" : "h-1.5 rounded-full bg-indigo-500"} style={{ width: `${(count / max) * 100}%` }} />
      </div>
    </>
  );
}

const PIPELINE_ORDER = [
  "New", "Shortlisted", "Preparing", "Approved", "Submission unconfirmed", "Applied",
  "Follow-up Due", "Interview", "Offer", "Rejected", "Ineligible", "Withdrawn", "Closed", "Duplicate", "Unverified",
];

export default function Dashboard() {
  const { data, error, loading } = useApi<Summary>("/summary");

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBox message={error} />;
  if (!data) return null;

  const max = Math.max(1, ...Object.values(data.counts));

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle={
          data.last_discovered_at
            ? `Last new job found ${relativeDate(data.last_discovered_at)} · ${data.total} jobs tracked`
            : "No jobs yet — use “Run discovery” in the sidebar to fetch your first batch."
        }
      />

      {data.unscored > 0 && (
        <div className="mb-6 flex flex-col gap-3 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 p-5 text-white shadow-sm sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <Sparkles className="mt-0.5 size-5 shrink-0" />
            <div>
              <p className="font-semibold">{data.unscored} jobs are waiting to be scored</p>
              <p className="text-sm text-indigo-100">
                Export them, paste into a Claude chat, and import the reply to rank them by real fit.
              </p>
            </div>
          </div>
          <Link
            to="/scoring"
            className="focus-ring inline-flex shrink-0 items-center gap-2 rounded-lg bg-white px-4 py-2 text-sm font-medium text-indigo-700 hover:bg-indigo-50"
          >
            Score jobs <ArrowRight className="size-4" />
          </Link>
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Jobs tracked" value={data.total} icon={<Briefcase className="size-5" />} to="/jobs" />
        <Kpi label="High priority" value={data.high_priority} icon={<Star className="size-5" />} to="/jobs?band=High+priority" tone="emerald" />
        <Kpi label="Not scored yet" value={data.unscored} icon={<Sparkles className="size-5" />} to="/scoring" tone="indigo" />
        <Kpi label="Awaiting approval" value={data.awaiting_approval} icon={<UserCheck className="size-5" />} to="/applications?tab=review" tone="amber" />
        <Kpi label="Applied" value={data.applied} icon={<Send className="size-5" />} to="/applications?tab=active" tone="violet" />
        <Kpi label="Follow-ups due" value={data.follow_ups_due} icon={<Clock className="size-5" />} to="/applications?tab=active" tone="orange" />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card
          className="lg:col-span-2"
          title="Top open opportunities"
          actions={<Link to="/jobs" className="text-xs font-medium text-indigo-600 hover:text-indigo-800">All jobs →</Link>}
          padded={false}
        >
          {data.top.length === 0 ? (
            <EmptyState icon={<Star className="size-8" />} title="No scored jobs yet">
              Scores appear here after you import Claude's evaluation on the Scoring page.
            </EmptyState>
          ) : (
            <>
              <TopList items={data.top.filter((j) => j.location_class !== "lahore_hybrid")} />
              {data.top.some((j) => j.location_class === "lahore_hybrid") && (
                <>
                  <p className="border-t border-slate-100 bg-violet-50/60 px-5 py-2 text-xs font-semibold uppercase tracking-wide text-violet-700">
                    Lahore Hybrid
                  </p>
                  <TopList items={data.top.filter((j) => j.location_class === "lahore_hybrid")} />
                </>
              )}
            </>
          )}
          {data.unverified > 0 && (
            <Link to="/jobs?status=Unverified" className="block border-t border-slate-100 px-5 py-2.5 text-xs text-amber-700 hover:bg-amber-50">
              {data.unverified} job{data.unverified === 1 ? "" : "s"} need a manual check (location, experience or duties not confirmed) →
            </Link>
          )}
        </Card>

        <Card title="Pipeline">
          {data.total === 0 ? (
            <p className="text-sm text-slate-500">Empty for now.</p>
          ) : (
            <ul className="space-y-2.5">
              {PIPELINE_ORDER.filter((s) => data.counts[s]).map((s) => (
                <li key={s}>
                  {s === "Ineligible" ? (
                    <div title="Failed the role, experience, location or date rules. Not listed on the Jobs page.">
                      <PipelineBar label={s} count={data.counts[s]} max={max} muted />
                    </div>
                  ) : (
                    <Link to={`/jobs?status=${encodeURIComponent(s)}`} className="group block">
                      <PipelineBar label={s} count={data.counts[s]} max={max} />
                    </Link>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card className="mt-6" title="Recent activity" padded={false}>
        {data.recent.length === 0 ? (
          <EmptyState icon={<Inbox className="size-8" />} title="No status changes yet" />
        ) : (
          <ul className="divide-y divide-slate-100">
            {data.recent.map((r, i) => (
              <li key={`${r.job_id}-${r.at}-${i}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-5 py-3 text-sm">
                <span className="w-32 shrink-0 text-xs text-slate-400">{formatDateTime(r.at)}</span>
                <Link to={`/jobs/${r.job_id}`} className="min-w-0 flex-1 truncate font-medium text-slate-800 hover:text-indigo-700">
                  {r.title} <span className="font-normal text-slate-500">· {r.company}</span>
                </Link>
                <span className="flex items-center gap-1.5">
                  <StatusBadge status={r.from_status} />
                  <ArrowRight className="size-3 text-slate-400" />
                  <StatusBadge status={r.to_status} />
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </>
  );
}
