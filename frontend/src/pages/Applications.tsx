import clsx from "clsx";
import { AlarmClock, ArrowRight, ClipboardCheck } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, errorMessage } from "../api";
import { Button, Card, EmptyState, ErrorBox, ExternalLinkButton, PageHeader, Spinner, StatusBadge } from "../components/ui";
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

export default function Applications() {
  const { notify, bumpData } = useApp();
  const [params, setParams] = useSearchParams();
  const tab = TABS.find((t) => t.key === params.get("tab")) ?? TABS[0];
  const { data, error, loading } = useApi<{ items: ApplicationItem[] }>("/applications");
  const [checking, setChecking] = useState(false);

  const items = data?.items ?? [];
  const counts = Object.fromEntries(TABS.map((t) => [t.key, items.filter((i) => t.statuses.includes(i.status)).length]));
  const visible = items.filter((i) => tab.statuses.includes(i.status));

  async function checkFollowUps() {
    setChecking(true);
    try {
      const { marked } = await api.post<{ marked: string[] }>("/follow-ups/refresh");
      notify(marked.length ? `${marked.length} application(s) are now due for follow-up` : "No follow-ups due today");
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
        subtitle="Every application moves through two approval checkpoints. You submit; the app only records."
        actions={
          <Button loading={checking} onClick={() => void checkFollowUps()} icon={<AlarmClock className="size-4" />}>
            Check follow-ups
          </Button>
        }
      />

      <div className="mb-4 flex gap-1 overflow-x-auto border-b border-slate-200">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => setParams({ tab: t.key }, { replace: true })}
            className={clsx(
              "focus-ring -mb-px flex shrink-0 items-center gap-2 border-b-2 px-3 py-2.5 text-sm font-medium",
              t.key === tab.key ? "border-indigo-600 text-indigo-700" : "border-transparent text-slate-500 hover:text-slate-800",
            )}
          >
            {t.label}
            <span className={clsx("rounded-full px-1.5 text-xs tabular-nums", t.key === tab.key ? "bg-indigo-100 text-indigo-700" : "bg-slate-100 text-slate-500")}>
              {counts[t.key] ?? 0}
            </span>
          </button>
        ))}
      </div>
      <p className="mb-4 text-sm text-slate-500">{tab.hint}</p>

      {error && <ErrorBox message={error} />}
      {loading && !data ? (
        <Spinner />
      ) : (
        <Card padded={false}>
          {visible.length === 0 ? (
            <EmptyState icon={<ClipboardCheck className="size-10" />} title="Nothing here yet">
              {tab.key === "review" ? (
                <>Shortlist a job and prepare its pack from the <Link to="/jobs" className="font-medium text-indigo-600">Jobs</Link> page.</>
              ) : null}
            </EmptyState>
          ) : (
            <ul className="divide-y divide-slate-100">
              {visible.map((i) => {
                const app = i.application;
                return (
                  <li key={i.job_id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link to={`/jobs/${i.job_id}`} className="truncate font-medium text-slate-900 hover:text-indigo-700">{i.title}</Link>
                        <StatusBadge status={i.status} />
                      </div>
                      <p className="mt-0.5 text-sm text-slate-500">{i.company} · {i.location || "—"}</p>
                      <p className="mt-1 flex flex-wrap gap-x-4 text-xs text-slate-500">
                        {i.status === "Preparing" && (
                          <span className={i.cover_note_ready ? "text-emerald-700" : "text-amber-700"}>
                            {i.cover_note_ready ? "Cover note ready" : "Cover note still a placeholder"}
                          </span>
                        )}
                        {app?.approval_at && <span>Approved {formatDate(app.approval_at)}</span>}
                        {app?.applied_date && <span>Applied {formatDate(app.applied_date)} via {app.channel}</span>}
                        {app?.submission_confirmation && <span>Ref: {app.submission_confirmation}</span>}
                        {app?.follow_up_date && i.status !== "Rejected" && (
                          <span className={i.status === "Follow-up Due" ? "font-medium text-orange-700" : ""}>
                            Follow up {formatDate(app.follow_up_date)}
                          </span>
                        )}
                      </p>
                    </div>
                    <div className="flex shrink-0 gap-2">
                      {i.status === "Approved" && (
                        <ExternalLinkButton href={i.application_url || i.official_job_url} size="sm" variant="success">
                          Apply
                        </ExternalLinkButton>
                      )}
                      <Link
                        to={`/jobs/${i.job_id}`}
                        className="focus-ring inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium text-indigo-700 ring-1 ring-inset ring-indigo-200 hover:bg-indigo-50"
                      >
                        Open <ArrowRight className="size-3.5" />
                      </Link>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
      )}
    </>
  );
}
