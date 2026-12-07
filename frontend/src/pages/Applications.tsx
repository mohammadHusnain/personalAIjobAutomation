import { AlarmClock, ArrowRight, ClipboardCheck } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, errorMessage } from "../api";
import {
  Badge, Button, ButtonLink, CompanyMark, EmptyState, ErrorState, ExternalLinkButton, JobRowSkeleton, PageHeader,
  StatusBadge, Tabs,
} from "../components/ui";
import { useApi, useApp } from "../context";
import { formatDate } from "../lib/format";
import type { ApplicationItem } from "../types";

const TABS = [
  { key: "review", label: "Awaiting approval", statuses: ["Preparing"], hint: "Packs you're drafting. Approve each one after checking the cover note." },
  { key: "ready", label: "Ready to apply", statuses: ["Approved"], hint: "Approved. Open the application page, submit it yourself, then record it." },
  { key: "unconfirmed", label: "Unconfirmed", statuses: ["Submission unconfirmed"], hint: "You reported submitting these but have no confirmation yet." },
  { key: "active", label: "Applied", statuses: ["Applied", "Follow-up Due", "Interview", "Offer"], hint: "Submitted and confirmed. Update the status as you hear back." },
  { key: "closed", label: "Closed", statuses: ["Rejected", "Withdrawn"], hint: "Finished applications, kept for your history." },
];

function Progress({ item }: { item: ApplicationItem }) {
  const app = item.application;
  return (
    <span className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-fg-muted">
      {item.status === "Preparing" && (
        <span className={item.cover_note_ready ? "text-success" : "text-warning"}>
          {item.cover_note_ready ? "Cover note ready" : "Cover note still a placeholder"}
        </span>
      )}
      {app?.approval_at && <span>Approved {formatDate(app.approval_at)}</span>}
      {app?.applied_date && <span>Applied {formatDate(app.applied_date)} via {app.channel}</span>}
      {app?.submission_confirmation && <span>Ref: {app.submission_confirmation}</span>}
      {app?.notes && <span className="max-w-xs truncate" title={app.notes}>{app.notes}</span>}
    </span>
  );
}

function FollowUp({ item }: { item: ApplicationItem }) {
  const date = item.application?.follow_up_date;
  if (!date || item.status === "Rejected") return <span className="text-fg-subtle">—</span>;
  return item.status === "Follow-up Due"
    ? <Badge tone="warning" icon={AlarmClock}>Due {formatDate(date)}</Badge>
    : <span className="text-fg-muted">{formatDate(date)}</span>;
}

function Actions({ item }: { item: ApplicationItem }) {
  return (
    <span className="flex shrink-0 justify-end gap-2">
      {item.status === "Approved" && (
        <ExternalLinkButton href={item.application_url || item.official_job_url} size="sm" variant="success">
          Apply
        </ExternalLinkButton>
      )}
      <ButtonLink to={`/jobs/${item.job_id}`} size="sm" variant="secondary">
        Open <ArrowRight className="size-3.5" aria-hidden />
      </ButtonLink>
    </span>
  );
}

export default function Applications() {
  const { notify, bumpData } = useApp();
  const [params, setParams] = useSearchParams();
  const tab = TABS.find((t) => t.key === params.get("tab")) ?? TABS[0];
  const { data, error, loading, reload } = useApi<{ items: ApplicationItem[] }>("/applications");
  const [checking, setChecking] = useState(false);

  const items = data?.items ?? [];
  const counts = Object.fromEntries(TABS.map((t) => [t.key, items.filter((i) => t.statuses.includes(i.status)).length]));
  const visible = items.filter((i) => tab.statuses.includes(i.status));

  async function checkFollowUps() {
    setChecking(true);
    try {
      const { marked } = await api.post<{ marked: string[] }>("/follow-ups/refresh");
      notify(marked.length ? `${marked.length} application(s) are now due for follow-up` : "No follow-ups due today", "info");
      bumpData();
    } catch (err) {
      notify(errorMessage(err), "error");
    } finally {
      setChecking(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Applications"
        subtitle="Every application passes two checkpoints you approve. You submit it yourself; the app only records what you did."
        actions={
          <Button loading={checking} onClick={() => void checkFollowUps()} icon={<AlarmClock className="size-4" aria-hidden />}>
            Check follow-ups
          </Button>
        }
      />

      <Tabs
        label="Application stage"
        value={tab.key}
        onChange={(v) => setParams({ tab: v }, { replace: true })}
        items={TABS.map((t) => ({ value: t.key, label: t.label, count: data ? counts[t.key] : undefined }))}
      />
      <p className="mb-4 mt-3 text-sm text-fg-muted">{tab.hint}</p>

      {error && !data && <ErrorState message={error} onRetry={reload} />}
      {loading && !data ? (
        <div className="rounded-card border border-border bg-surface"><JobRowSkeleton rows={3} /></div>
      ) : visible.length === 0 ? (
        <div className="rounded-card border border-dashed border-border-strong bg-surface">
          <EmptyState
            icon={<ClipboardCheck />}
            title="Nothing here yet"
            action={tab.key === "review" ? <ButtonLink to="/jobs" variant="primary">Find a job</ButtonLink> : undefined}
          >
            {tab.key === "review"
              ? "Shortlist a job from its page, then prepare its application pack."
              : "Applications move here as you progress them."}
          </EmptyState>
        </div>
      ) : (
        <>
          {/* Desktop table */}
          <div className="hidden overflow-hidden rounded-card border border-border bg-surface shadow-card md:block">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-[11px] font-semibold uppercase tracking-wider text-fg-subtle">
                  <th scope="col" className="px-5 py-2.5">Job</th>
                  <th scope="col" className="px-3 py-2.5">Status</th>
                  <th scope="col" className="px-3 py-2.5">Progress</th>
                  <th scope="col" className="px-3 py-2.5">Follow up</th>
                  <th scope="col" className="px-5 py-2.5"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {visible.map((i) => (
                  <tr key={i.job_id} className="transition-colors hover:bg-subtle/60">
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-3">
                        <CompanyMark name={i.company} size="sm" />
                        <div className="min-w-0">
                          <Link to={`/jobs/${i.job_id}`} className="focus-ring block truncate rounded font-medium text-fg hover:text-accent">{i.title}</Link>
                          <p className="truncate text-xs text-fg-muted">{i.company} · {i.location || "—"}</p>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-3"><StatusBadge status={i.status} /></td>
                    <td className="max-w-[18rem] px-3 py-3"><Progress item={i} /></td>
                    <td className="whitespace-nowrap px-3 py-3 text-xs"><FollowUp item={i} /></td>
                    <td className="px-5 py-3"><Actions item={i} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Phone cards */}
          <ul className="space-y-2.5 md:hidden">
            {visible.map((i) => (
              <li key={i.job_id} className="rounded-card border border-border bg-surface p-4 shadow-card">
                <div className="flex items-start gap-3">
                  <CompanyMark name={i.company} size="sm" />
                  <div className="min-w-0 flex-1">
                    <Link to={`/jobs/${i.job_id}`} className="font-medium text-fg">{i.title}</Link>
                    <p className="text-xs text-fg-muted">{i.company} · {i.location || "—"}</p>
                    <div className="mt-2 flex flex-wrap items-center gap-2"><StatusBadge status={i.status} /><FollowUp item={i} /></div>
                    <div className="mt-2"><Progress item={i} /></div>
                  </div>
                </div>
                <div className="mt-3 border-t border-border pt-3"><Actions item={i} /></div>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}
