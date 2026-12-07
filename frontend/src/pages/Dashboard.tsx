import {
  ArrowRight, Bookmark, Briefcase, CheckCircle2, ClipboardCheck, Eye, EyeOff, RefreshCw, Send, Sparkles,
  TriangleAlert, type LucideIcon,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  Badge, ButtonLink, Callout, Card, CompanyMark, EmptyState, ErrorState, MeterList, PageHeader, PageSkeleton,
  ScoreRing, type MeterRow,
} from "../components/ui";
import { useApi } from "../context";
import { RefreshStatusLine, useRefresh } from "../features/refresh/refresh";
import {
  LOCATION_CLASS_LABELS, ROLE_FAMILY_LABELS, formatClock, relativeDate, relativeTime,
} from "../lib/format";
import type { ActivityItem, SourcesResponse, Summary } from "../types";

function greeting(): string {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

function StatTile({ label, value, to, icon: Icon, hint }: {
  label: string;
  value: number;
  to: string;
  icon: LucideIcon;
  hint?: string;
}) {
  return (
    <Link
      to={to}
      title={hint}
      className="focus-ring group flex flex-col rounded-card border border-border bg-surface p-4 shadow-card transition-[border-color,box-shadow,transform] duration-150 hover:-translate-y-px hover:border-border-strong hover:shadow-raised"
    >
      <span className="flex items-center justify-between text-fg-subtle">
        <Icon className="size-4" aria-hidden />
        <ArrowRight className="size-3.5 opacity-0 transition-[opacity,transform] duration-150 group-hover:translate-x-0.5 group-hover:opacity-100" aria-hidden />
      </span>
      <span className="mt-3 text-2xl font-semibold text-fg">{value}</span>
      <span className="mt-0.5 text-xs font-medium text-fg-muted">{label}</span>
    </Link>
  );
}

const ACTIVITY_ICON: Record<ActivityItem["kind"], LucideIcon> = {
  visit: Eye, save: Bookmark, status: ClipboardCheck, refresh: RefreshCw,
};

function Activity({ items }: { items: ActivityItem[] }) {
  if (items.length === 0) {
    return <p className="text-sm text-fg-subtle">Nothing yet. Visits, saves, status changes and refreshes appear here.</p>;
  }
  return (
    <ol className="relative space-y-4 border-l border-border pl-5">
      {items.map((a, i) => {
        const Icon = ACTIVITY_ICON[a.kind];
        return (
          <li key={`${a.kind}-${a.at}-${i}`} className="relative">
            <span className="absolute -left-[29px] top-0.5 flex size-[18px] items-center justify-center rounded-full border border-border bg-surface text-fg-subtle">
              <Icon className="size-2.5" aria-hidden />
            </span>
            <p className="text-[13px] text-fg">
              {a.job_id ? (
                <Link to={`/jobs/${a.job_id}`} className="font-medium hover:text-accent">{a.title}</Link>
              ) : (
                <span className="font-medium">Job refresh</span>
              )}
              <span className="text-fg-muted"> — {a.kind === "visit" ? "opened" : a.kind === "save" ? "saved" : a.detail}</span>
            </p>
            <p className="text-xs text-fg-subtle">
              {a.company && `${a.company} · `}{relativeTime(a.at)}
              {a.kind === "visit" && a.detail !== "opened 1×" && ` · ${a.detail}`}
            </p>
          </li>
        );
      })}
    </ol>
  );
}

const PIPELINE = ["New", "Shortlisted", "Preparing", "Approved", "Submission unconfirmed", "Applied",
  "Follow-up Due", "Interview", "Offer", "Rejected", "Withdrawn", "Closed", "Unverified"];

export default function Dashboard() {
  const { data, error, loading, reload } = useApi<Summary>("/summary");
  const { data: sources } = useApi<SourcesResponse>("/sources");
  const { status } = useRefresh();

  if (loading && !data) return <PageSkeleton />;
  if (error && !data) return <ErrorState message={error} onRetry={reload} />;
  if (!data) return null;

  const dist = data.distribution;
  const rows = (key: keyof Summary["distribution"], labels: Record<string, string>, param?: string): MeterRow[] =>
    Object.entries(dist[key]).map(([k, v]) => ({
      key: k,
      label: labels[k] ?? k,
      value: v,
      to: param ? `/jobs?within=30&${param}=${encodeURIComponent(k)}` : undefined,
    }));
  const expParam: Record<string, string> = { "0–1 years": "0-1", "1–2 years": "1-2" };
  const pipelineTotal = PIPELINE.reduce((n, s) => n + (data.counts[s] ?? 0), 0);
  const inProgress = (data.counts.Preparing ?? 0) + (data.counts.Approved ?? 0);
  const failedSources = (sources?.items ?? []).filter((s) => s.enabled && s.last_error && s.last_attempt_at !== s.last_success_at);

  return (
    <>
      <PageHeader
        title={greeting()}
        subtitle="Here is where your job search stands. Every number comes from your local database."
        meta={<RefreshStatusLine />}
      />

      {data.unscored > 0 && (
        <div className="mb-6">
          <Callout
            tone="accent"
            icon={<Sparkles />}
            title={`${data.unscored} job${data.unscored === 1 ? " is" : "s are"} waiting for a Claude match score`}
            action={<ButtonLink to="/matches?tab=score" variant="primary" size="sm">Score jobs</ButtonLink>}
          >
            Export them, paste into a Claude chat and import the reply to rank them by real fit.
          </Callout>
        </div>
      )}

      <section aria-label="Key numbers" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-7">
        <StatTile label="Eligible jobs" value={data.eligible} to="/jobs?within=30" icon={Briefcase} hint="Posted in the last 30 days and passing every rule" />
        <StatTile label="Found in 24h" value={data.new_24h} to="/jobs" icon={Sparkles} />
        <StatTile label="Not visited" value={data.unvisited} to="/jobs?within=30&visited=no" icon={EyeOff} />
        <StatTile label="Visited" value={data.visited} to="/visited" icon={Eye} />
        <StatTile label="Saved" value={data.saved} to="/saved" icon={Bookmark} />
        <StatTile label="Applications in progress" value={inProgress} to="/applications" icon={ClipboardCheck} hint="Preparing or approved" />
        <StatTile label="Applied" value={data.applied} to="/applications?tab=active" icon={Send} />
      </section>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card
            title="Recent opportunities"
            description="Most recently found eligible jobs"
            padded={false}
            actions={<Link to="/jobs?within=30&sort=discovered" className="text-xs font-medium text-accent hover:underline">View all</Link>}
          >
            {data.recent_jobs.length === 0 ? (
              <EmptyState icon={<Briefcase />} title="No eligible jobs in the last 30 days">
                Refresh jobs from the header, or add one from a link on the Discover page.
              </EmptyState>
            ) : (
              <ul className="divide-y divide-border">
                {data.recent_jobs.map((j) => (
                  <li key={j.job_id}>
                    <Link to={`/jobs/${j.job_id}`} className="focus-ring flex items-center gap-3.5 px-5 py-3 transition-colors hover:bg-subtle">
                      <CompanyMark name={j.company} size="sm" />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium text-fg">{j.title}</span>
                        <span className="block truncate text-xs text-fg-muted">
                          {j.company} · {LOCATION_CLASS_LABELS[j.location_class] ?? (j.location || "—")} · found {relativeDate(j.discovered_at)}
                        </span>
                      </span>
                      {j.is_new && <Badge tone="warning">Just found</Badge>}
                      {j.visited && <Badge icon={CheckCircle2}>Visited</Badge>}
                      <ScoreRing score={j.score} preScore={j.pre_score} size="sm" />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {data.top.length > 0 && (
            <Card title="Top Claude matches" description="Open jobs with the highest match score" padded={false}
              actions={<Link to="/matches" className="text-xs font-medium text-accent hover:underline">All matches</Link>}>
              <ul className="divide-y divide-border">
                {data.top.map((j) => (
                  <li key={j.job_id}>
                    <Link to={`/jobs/${j.job_id}`} className="focus-ring flex items-center gap-3.5 px-5 py-3 transition-colors hover:bg-subtle">
                      <ScoreRing score={j.score} size="sm" />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium text-fg">{j.title}</span>
                        <span className="block truncate text-xs text-fg-muted">
                          {j.company} · {LOCATION_CLASS_LABELS[j.location_class] ?? (j.location || "—")}
                        </span>
                      </span>
                      {j.visited && <Badge icon={CheckCircle2}>Visited</Badge>}
                      <Badge>{j.band}</Badge>
                    </Link>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card title="Where the eligible jobs are" description={`${data.eligible} jobs posted in the last 30 days`}>
            <div className="grid grid-cols-1 gap-8 sm:grid-cols-2">
              <div>
                <p className="mb-3 text-xs font-semibold text-fg-muted">By role</p>
                <MeterList label="Jobs by role" total={data.eligible} rows={rows("role", ROLE_FAMILY_LABELS, "role_family")} />
              </div>
              <div>
                <p className="mb-3 text-xs font-semibold text-fg-muted">By location</p>
                <MeterList label="Jobs by location" total={data.eligible} rows={rows("location", LOCATION_CLASS_LABELS, "location_class")} />
              </div>
              <div>
                <p className="mb-3 text-xs font-semibold text-fg-muted">By experience asked</p>
                <MeterList
                  label="Jobs by experience"
                  total={data.eligible}
                  rows={Object.entries(dist.experience).map(([k, v]) => ({
                    key: k, label: k, value: v, to: expParam[k] ? `/jobs?within=30&experience=${expParam[k]}` : undefined,
                  }))}
                />
              </div>
              <div>
                <p className="mb-3 text-xs font-semibold text-fg-muted">By source</p>
                <MeterList label="Jobs by source" total={data.eligible} rows={rows("source", data.source_labels, "source")} />
              </div>
            </div>
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Job refresh" description={status ? `Every ${status.interval_hours} h · ${status.timezone}` : undefined}>
            <dl className="space-y-2.5 text-sm">
              <div className="flex justify-between gap-3">
                <dt className="text-fg-muted">Last run</dt>
                <dd className="text-right"><RefreshStatusLine /></dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-fg-muted">Last success</dt>
                <dd className="text-fg">{status?.last_success_at ? relativeTime(status.last_success_at) : "Never"}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-fg-muted">Next automatic</dt>
                <dd className="text-fg">{status ? formatClock(status.next_run_at) : "—"}</dd>
              </div>
            </dl>
            {status?.stale && (
              <p className="mt-3 flex gap-2 text-xs text-warning">
                <TriangleAlert className="mt-px size-3.5 shrink-0" aria-hidden />
                No successful refresh in the last {status.interval_hours}+ hours. Is the PC asleep, or is the schedule not installed?
              </p>
            )}
            {failedSources.length > 0 && (
              <div className="mt-4 border-t border-border pt-3">
                <p className="mb-1.5 text-xs font-semibold text-danger">Sources whose last attempt failed</p>
                <ul className="space-y-1 text-xs text-fg-muted">
                  {failedSources.map((s) => <li key={s.name}><span className="font-medium text-fg">{s.display_name}</span> — {s.last_error.slice(0, 90)}</li>)}
                </ul>
              </div>
            )}
            <Link to="/settings" className="mt-4 inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
              Refresh history <ArrowRight className="size-3" aria-hidden />
            </Link>
          </Card>

          <Card title="Activity">
            <Activity items={data.activity} />
          </Card>

          <Card title="Pipeline" description="Every tracked job by status">
            <MeterList
              label="Jobs by status"
              total={Math.max(1, pipelineTotal)}
              rows={PIPELINE.filter((s) => data.counts[s]).map((s) => ({
                key: s,
                label: s === "Unverified" ? "Needs check" : s,
                value: data.counts[s],
                to: `/jobs?status=${encodeURIComponent(s)}&within=30`,
              }))}
              emptyText="No jobs tracked yet."
            />
            {(data.counts.Ineligible ?? 0) > 0 && (
              <p className="mt-3 text-[11px] text-fg-subtle">
                Plus {data.counts.Ineligible} ineligible jobs, kept for history but never listed.
              </p>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
