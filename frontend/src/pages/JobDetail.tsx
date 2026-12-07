import clsx from "clsx";
import {
  AlertTriangle, ArrowLeft, Building2, CalendarDays, Check, ClipboardCopy, ExternalLink, FileText,
  History, Info, MapPin, Send, ShieldCheck, Sparkles, Wallet,
} from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api";
import { Modal } from "../components/Modal";
import {
  BandBadge, Button, Card, ErrorBox, ExternalLinkButton, Field, PostingButton, ScoreBadge, Spinner,
  StatusBadge, inputClass,
} from "../components/ui";
import { useApi, useApp } from "../context";
import { formatDate, formatDateTime, relativeDate, safeUrl, workModeLabel } from "../lib/format";
import { NOT_VISITED, useRecordVisit } from "../lib/visits";
import type { JobDetail as Detail, VisitInfo } from "../types";

const STEPS = ["Shortlist", "Prepare pack", "Approve", "Apply & record"];

function stepIndex(status: string): number {
  if (["New", "Unverified", "Ineligible"].includes(status)) return 0;
  if (status === "Shortlisted") return 1;
  if (status === "Preparing") return 2;
  if (status === "Approved" || status === "Submission unconfirmed") return 3;
  return 4;
}

const DESTRUCTIVE = new Set(["Withdrawn", "Closed", "Rejected", "Ineligible", "Duplicate"]);

function Meta({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return <span className="inline-flex items-center gap-1.5">{icon}{children}</span>;
}

function EvaluationCard({ d }: { d: Detail }) {
  const ev = d.evaluation;
  if (!ev) {
    return (
      <Card title="Fit evaluation">
        <div className="flex items-start gap-4">
          <ScoreBadge score={null} preScore={d.pre_score} large />
          <div className="text-sm text-slate-600">
            <p className="font-medium text-slate-800">Not scored by Claude yet</p>
            <p className="mt-1">
              The keyword pre-score is {Math.round(d.pre_score)}/100. For a real fit score across the 7 dimensions,{" "}
              <Link to="/scoring" className="font-medium text-indigo-600 hover:text-indigo-800">score this batch</Link>.
            </p>
          </div>
        </div>
      </Card>
    );
  }
  return (
    <Card title="Fit evaluation" actions={<span className="text-xs text-slate-400">Scored {relativeDate(ev.evaluated_at)}</span>}>
      <div className="flex flex-col gap-6 sm:flex-row">
        <div className="flex flex-col items-center gap-2 sm:w-32">
          <ScoreBadge score={ev.total_score} large />
          <BandBadge band={ev.fit_band} />
        </div>
        <div className="flex-1 space-y-2.5">
          {ev.dimensions.map((dim) => (
            <div key={dim.key}>
              <div className="mb-1 flex justify-between text-xs">
                <span className="font-medium text-slate-600">{dim.label}</span>
                <span className="tabular-nums text-slate-500">{Math.round(dim.score)}</span>
              </div>
              <div className="h-1.5 rounded-full bg-slate-100">
                <div
                  className={clsx("h-1.5 rounded-full", dim.score >= 80 ? "bg-emerald-500" : dim.score >= 65 ? "bg-amber-500" : dim.score >= 50 ? "bg-slate-400" : "bg-rose-400")}
                  style={{ width: `${Math.min(100, Math.max(0, dim.score))}%` }}
                />
              </div>
            </div>
          ))}
        </div>
      </div>
      {(ev.rationale || ev.missing_requirements || ev.next_action) && (
        <dl className="mt-5 grid gap-3 border-t border-slate-100 pt-4 text-sm sm:grid-cols-3">
          {ev.rationale && (
            <div className="sm:col-span-3">
              <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">Why</dt>
              <dd className="mt-0.5 text-slate-700">{ev.rationale}</dd>
            </div>
          )}
          {ev.missing_requirements && (
            <div className="sm:col-span-2">
              <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">Gaps</dt>
              <dd className="mt-0.5 text-slate-700">{ev.missing_requirements}</dd>
            </div>
          )}
          {ev.next_action && (
            <div>
              <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">Suggested</dt>
              <dd className="mt-0.5 text-slate-700">{ev.next_action}</dd>
            </div>
          )}
        </dl>
      )}
    </Card>
  );
}

function Stepper({ status }: { status: string }) {
  const current = stepIndex(status);
  return (
    <ol className="mb-5 grid grid-cols-4 gap-1.5">
      {STEPS.map((label, i) => (
        <li key={label} className="text-center">
          <div className={clsx("mx-auto h-1.5 rounded-full", i < current ? "bg-emerald-500" : i === current ? "bg-indigo-500" : "bg-slate-200")} />
          <p className={clsx("mt-1.5 text-[11px] font-medium", i === current ? "text-indigo-700" : i < current ? "text-emerald-700" : "text-slate-400")}>
            {label}
          </p>
        </li>
      ))}
    </ol>
  );
}

function WorkflowPanel({ d, onChange }: { d: Detail; onChange: (next: Detail) => void }) {
  const { notify } = useApp();
  const job = d.job;
  const [busy, setBusy] = useState<string | null>(null);
  const [cover, setCover] = useState(d.pack.cover_note_ready ? d.pack.cover_note.trim() : "");
  const [approvalNote, setApprovalNote] = useState("");
  const [verified, setVerified] = useState(false);
  const [record, setRecord] = useState({ channel: "Company website", confirmation: "", cv_version: "", follow_up_days: 7, notes: "" });
  const [error, setError] = useState<ApiError | null>(null);
  const [confirmTarget, setConfirmTarget] = useState<string | null>(null);
  const [transitionNote, setTransitionNote] = useState("");

  useEffect(() => {
    setCover(d.pack.cover_note_ready ? d.pack.cover_note.trim() : "");
  }, [d.pack.cover_note, d.pack.cover_note_ready]);

  async function act(label: string, fn: () => Promise<Detail>, success: string) {
    setBusy(label);
    setError(null);
    try {
      const next = await fn();
      onChange(next);
      notify(success);
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(errorMessage(err), 0));
    } finally {
      setBusy(null);
    }
  }

  const setStatus = (status: string, note = "") =>
    act(status, () => api.post<Detail>(`/jobs/${job.job_id}/status`, { status, note }), `Moved to ${status}`);

  async function copyPrompt() {
    try {
      const { prompt } = await api.get<{ prompt: string }>(`/jobs/${job.job_id}/prompt`);
      await navigator.clipboard.writeText(prompt);
      notify("Drafting prompt copied — paste it into a Claude chat");
    } catch (err) {
      notify(errorMessage(err), "error");
    }
  }

  const applyUrl = safeUrl(job.application_url) ?? safeUrl(job.official_job_url);
  const shownAbove = ["New", "Unverified", "Ineligible"].includes(job.status) ? ["Shortlisted", "New"] : [];
  const otherTransitions = d.allowed_transitions.filter((s) => !shownAbove.includes(s));

  let body: ReactNode;
  switch (job.status) {
    case "New":
    case "Unverified":
    case "Ineligible":
      body = (
        <div className="space-y-3">
          <p className="text-sm text-slate-600">
            {job.status === "Ineligible"
              ? "This job was marked ineligible (see the blockers above). You can reopen it if that was wrong."
              : "Interested? Shortlist it to start an application pack."}
          </p>
          {d.allowed_transitions.includes("Shortlisted") && (
            <Button variant="primary" className="w-full" loading={busy === "Shortlisted"} onClick={() => setStatus("Shortlisted")} icon={<Check className="size-4" />}>
              Shortlist this job
            </Button>
          )}
          {d.allowed_transitions.includes("New") && (
            <Button className="w-full" loading={busy === "New"} onClick={() => setStatus("New", "Reopened from UI")}>
              Reopen as New
            </Button>
          )}
        </div>
      );
      break;
    case "Shortlisted":
      body = (
        <div className="space-y-3">
          <p className="text-sm text-slate-600">
            Build the application pack: job summary, your verified profile facts, and a Claude prompt for drafting the cover note.
          </p>
          <Button
            variant="primary"
            className="w-full"
            loading={busy === "prepare"}
            icon={<FileText className="size-4" />}
            onClick={() => act("prepare", () => api.post<Detail>(`/jobs/${job.job_id}/prepare`), "Application pack ready")}
          >
            Prepare application pack
          </Button>
        </div>
      );
      break;
    case "Preparing":
      body = (
        <div className="space-y-4">
          <div className="rounded-lg bg-indigo-50 p-3 text-xs text-indigo-900">
            <p className="font-medium">1. Draft your cover note</p>
            <p className="mt-0.5 text-indigo-800">
              Copy the drafting prompt into a Claude chat. It only contains your real profile facts.
            </p>
            <Button size="sm" className="mt-2" onClick={() => void copyPrompt()} icon={<ClipboardCopy className="size-3.5" />}>
              Copy drafting prompt
            </Button>
          </div>
          <Field label="2. Cover note (edit until every claim is true)">
            <textarea
              rows={9}
              value={cover}
              onChange={(e) => setCover(e.target.value)}
              placeholder="Paste and edit your cover note here…"
              className={inputClass}
            />
          </Field>
          <Button
            className="w-full"
            loading={busy === "cover"}
            disabled={!cover.trim()}
            onClick={() => act("cover", () => api.put<Detail>(`/jobs/${job.job_id}/cover-note`, { text: cover }), "Cover note saved")}
          >
            Save cover note
          </Button>
          <div className="space-y-3 rounded-lg border border-slate-200 p-3">
            <p className="flex items-center gap-1.5 text-sm font-medium text-slate-800">
              <ShieldCheck className="size-4 text-violet-600" /> 3. Approve (checkpoint 1)
            </p>
            {!d.pack.cover_note_ready && (
              <p className="text-xs text-amber-700">Save a real cover note first — approval stays locked until then.</p>
            )}
            <Field label="What did you verify?">
              <input value={approvalNote} onChange={(e) => setApprovalNote(e.target.value)} placeholder="e.g. All claims match my profile" className={inputClass} />
            </Field>
            <label className="flex items-start gap-2 text-xs text-slate-600">
              <input type="checkbox" checked={verified} onChange={(e) => setVerified(e.target.checked)} className="mt-0.5 rounded border-slate-300 text-violet-600 focus:ring-violet-500" />
              I've checked every claim against my real experience. Nothing is invented or inflated.
            </label>
            <Button
              variant="primary"
              className="w-full bg-violet-600 hover:bg-violet-700 disabled:bg-violet-300"
              disabled={!d.pack.cover_note_ready || !approvalNote.trim() || !verified}
              loading={busy === "approve"}
              onClick={() => act("approve", () => api.post<Detail>(`/jobs/${job.job_id}/approve`, { note: approvalNote }), "Approved. Nothing has been sent.")}
            >
              Approve application
            </Button>
          </div>
        </div>
      );
      break;
    case "Approved":
    case "Submission unconfirmed": {
      const unconfirmed = job.status === "Submission unconfirmed";
      const save = (withConfirmation: boolean) =>
        act(
          "record",
          () => api.post<Detail>(`/jobs/${job.job_id}/record`, {
            ...record,
            confirmation: withConfirmation ? record.confirmation : "",
          }),
          withConfirmation ? "Recorded as Applied — follow-up scheduled" : "Saved as submitted, awaiting confirmation",
        );
      body = (
        <div className="space-y-4">
          {!unconfirmed && (
            <div className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-900">
              <p className="font-medium">Approved — ready to apply</p>
              <p className="mt-0.5 text-xs text-emerald-800">
                Open the company's application page and submit it yourself. This app never submits anything.
              </p>
              {applyUrl ? (
                <a
                  href={applyUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="focus-ring mt-3 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-600 px-3.5 py-2 text-sm font-medium text-white shadow-sm hover:bg-emerald-700"
                >
                  Open application page <ExternalLink className="size-4" />
                </a>
              ) : (
                <p className="mt-2 text-xs text-amber-800">No application link was found for this job. Search the company's careers page.</p>
              )}
            </div>
          )}
          {unconfirmed && (
            <div className="rounded-lg bg-yellow-50 p-3 text-xs text-yellow-900">
              You reported submitting this, but there's no confirmation yet, so it is <b>not</b> marked Applied.
              Add the confirmation when you get it.
            </div>
          )}
          <p className="text-sm font-medium text-slate-800">{unconfirmed ? "Add confirmation" : "After you submit — record it (checkpoint 2)"}</p>
          <Field label="How did you apply?">
            <select value={record.channel} onChange={(e) => setRecord({ ...record, channel: e.target.value })} className={inputClass}>
              {["Company website", "Email", "LinkedIn", "Mustakbil", "Rozee", "Workable", "Referral", "Other"].map((c) => <option key={c}>{c}</option>)}
            </select>
          </Field>
          <Field label="Confirmation" hint="Reference number, confirmation email subject, or portal screenshot name.">
            <input value={record.confirmation} onChange={(e) => setRecord({ ...record, confirmation: e.target.value })} className={inputClass} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="CV version">
              <input value={record.cv_version} onChange={(e) => setRecord({ ...record, cv_version: e.target.value })} placeholder="e.g. cv-frontend-v3" className={inputClass} />
            </Field>
            <Field label="Follow up after (days)">
              <input type="number" min={1} max={90} value={record.follow_up_days} onChange={(e) => setRecord({ ...record, follow_up_days: Number(e.target.value) || 7 })} className={inputClass} />
            </Field>
          </div>
          <Button variant="success" className="w-full" disabled={!record.confirmation.trim()} loading={busy === "record"} icon={<Send className="size-4" />} onClick={() => void save(true)}>
            Record as applied
          </Button>
          {!unconfirmed && (
            <Button variant="ghost" className="w-full" loading={busy === "record"} onClick={() => void save(false)}>
              I submitted but have no confirmation yet
            </Button>
          )}
        </div>
      );
      break;
    }
    default:
      body = (
        <p className="text-sm text-slate-600">
          {["Withdrawn", "Closed", "Duplicate"].includes(job.status)
            ? "This job is closed. Its history is kept below."
            : "Application submitted. Update the status as you hear back."}
        </p>
      );
  }

  return (
    <Card title="Application workflow">
      <Stepper status={job.status} />
      {error && <div className="mb-4"><ErrorBox message={error.message} details={error.details} /></div>}
      {body}
      {otherTransitions.length > 0 && (
        <div className="mt-5 border-t border-slate-100 pt-4">
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-400">Update status</p>
          <div className="flex flex-wrap gap-2">
            {otherTransitions.map((s) => (
                <Button
                  key={s}
                  size="sm"
                  variant={DESTRUCTIVE.has(s) ? "danger" : "secondary"}
                  loading={busy === s}
                  onClick={() => (DESTRUCTIVE.has(s) ? setConfirmTarget(s) : void setStatus(s))}
                >
                  {s}
                </Button>
              ))}
          </div>
        </div>
      )}
      <Modal
        open={confirmTarget !== null}
        title={`Move to “${confirmTarget}”?`}
        onClose={() => setConfirmTarget(null)}
        footer={
          <>
            <Button onClick={() => setConfirmTarget(null)}>Cancel</Button>
            <Button
              variant="primary"
              onClick={() => {
                const target = confirmTarget!;
                setConfirmTarget(null);
                void setStatus(target, transitionNote);
                setTransitionNote("");
              }}
            >
              Confirm
            </Button>
          </>
        }
      >
        <p className="mb-3 text-sm text-slate-600">
          {confirmTarget === "Withdrawn" || confirmTarget === "Closed" || confirmTarget === "Duplicate"
            ? "This is final: the job can't move to another status afterwards."
            : "This changes the job's status and is recorded in its history."}
        </p>
        <Field label="Note (optional)">
          <input value={transitionNote} onChange={(e) => setTransitionNote(e.target.value)} className={inputClass} />
        </Field>
      </Modal>
    </Card>
  );
}

export default function JobDetail() {
  const { jobId } = useParams();
  const { data, setData, error, loading } = useApi<Detail>(`/jobs/${jobId}`);
  const applyVisit = useCallback((_id: string, visit: VisitInfo) => {
    setData((d) => (d ? { ...d, visit } : d));
  }, [setData]);
  const recordVisit = useRecordVisit(applyVisit);
  const [showFull, setShowFull] = useState(false);

  if (loading && !data) return <Spinner />;
  if (error) {
    return (
      <>
        <Link to="/jobs" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800">
          <ArrowLeft className="size-4" /> Jobs
        </Link>
        <ErrorBox message={error} />
      </>
    );
  }
  if (!data) return null;
  const { job, application: app } = data;
  const description = job.description_summary;
  const long = description.length > 900;

  return (
    <>
      <Link to="/jobs" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800">
        <ArrowLeft className="size-4" /> Jobs
      </Link>

      <div className="mb-6 rounded-xl bg-white p-6 shadow-sm ring-1 ring-slate-200">
        <div className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
          <div className="min-w-0">
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <StatusBadge status={job.status} />
              <BandBadge band={data.evaluation?.fit_band ?? null} />
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{job.title}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-slate-600">
              <Meta icon={<Building2 className="size-4 text-slate-400" />}>{job.company}</Meta>
              <Meta icon={<MapPin className="size-4 text-slate-400" />}>
                {job.location || "Location unknown"}{job.work_mode && ` · ${workModeLabel(job.work_mode)}`}
              </Meta>
              <Meta icon={<CalendarDays className="size-4 text-slate-400" />}>
                {job.posted_date ? `Posted ${formatDate(job.posted_date)}` : `Found ${relativeDate(job.discovered_at)}`}
              </Meta>
              {job.salary && <Meta icon={<Wallet className="size-4 text-slate-400" />}>{job.salary}</Meta>}
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <PostingButton
              size="md"
              href={job.official_job_url || job.application_url}
              visit={data.visit ?? NOT_VISITED}
              onOpen={() => void recordVisit(job.job_id, data.visit ?? NOT_VISITED)}
            />
            {job.application_url && job.application_url !== job.official_job_url && (
              <ExternalLinkButton href={job.application_url}>Application page</ExternalLinkButton>
            )}
          </div>
        </div>
      </div>

      {data.blockers.length > 0 && (
        <div role="alert" className="mb-6 flex gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
          <AlertTriangle className="mt-0.5 size-5 shrink-0 text-rose-500" />
          <div>
            <p className="font-medium">Likely not a fit for your criteria</p>
            <ul className="mt-1 list-disc pl-5">
              {data.blockers.map((b) => <li key={b}>{b}</li>)}
            </ul>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <EvaluationCard d={data} />

          <Card title="Job description">
            {description ? (
              <>
                <p className={clsx("whitespace-pre-line text-sm leading-relaxed text-slate-700", !showFull && long && "line-clamp-[12]")}>
                  {description}
                </p>
                {long && (
                  <button onClick={() => setShowFull(!showFull)} className="mt-2 text-sm font-medium text-indigo-600 hover:text-indigo-800">
                    {showFull ? "Show less" : "Show more"}
                  </button>
                )}
                <p className="mt-4 flex items-center gap-1.5 text-xs text-slate-400">
                  <Info className="size-3.5" /> Summary text captured from the source. Open the posting for the full, current version.
                </p>
              </>
            ) : (
              <p className="text-sm text-slate-500">The source didn't include a description. Open the job posting to read it.</p>
            )}
          </Card>

          <Card title="Details">
            <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
              {[
                ["Experience", job.experience_range || "Not stated"],
                ["Salary", job.salary || "Not stated"],
                ["Work mode", workModeLabel(job.work_mode) || "Not stated"],
                ["Skills listed", job.key_skills || "—"],
                ["First found", formatDateTime(job.discovered_at)],
                ["Job ID", job.job_id],
              ].map(([k, v]) => (
                <div key={k}>
                  <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">{k}</dt>
                  <dd className="mt-0.5 break-words text-slate-700">{v}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-5 border-t border-slate-100 pt-4">
              <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-400">Seen on</p>
              <ul className="space-y-1.5 text-sm">
                {(data.sources.length ? data.sources : [{ source: job.source, source_url: job.source_url, discovered_at: job.discovered_at }]).map((s) => (
                  <li key={`${s.source}-${s.source_url}`} className="flex items-center justify-between gap-3">
                    <span className="font-medium capitalize text-slate-700">{s.source}</span>
                    {safeUrl(s.source_url) ? (
                      <a href={safeUrl(s.source_url)!} target="_blank" rel="noopener noreferrer" className="inline-flex min-w-0 items-center gap-1 truncate text-indigo-600 hover:text-indigo-800">
                        <span className="truncate">{s.source_url}</span> <ExternalLink className="size-3.5 shrink-0" />
                      </a>
                    ) : (
                      <span className="text-slate-400">no link</span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          </Card>

          <Card
            title="Company research"
            actions={
              <Link to={`/companies?edit=${encodeURIComponent(job.company)}`} className="text-xs font-medium text-indigo-600 hover:text-indigo-800">
                {data.company ? "Edit" : "Add research"}
              </Link>
            }
          >
            {data.company ? (
              <dl className="grid gap-3 text-sm sm:grid-cols-2">
                {data.company.product_industry && (
                  <div><dt className="text-xs text-slate-400">Industry</dt><dd className="text-slate-700">{data.company.product_industry}</dd></div>
                )}
                {safeUrl(data.company.website) && (
                  <div><dt className="text-xs text-slate-400">Website</dt><dd><a className="text-indigo-600 hover:underline" href={safeUrl(data.company.website)!} target="_blank" rel="noopener noreferrer">{data.company.website}</a></dd></div>
                )}
                {data.company.research_notes && (
                  <div className="sm:col-span-2"><dt className="text-xs text-slate-400">Notes</dt><dd className="whitespace-pre-line text-slate-700">{data.company.research_notes}</dd></div>
                )}
              </dl>
            ) : (
              <p className="text-sm text-slate-500">No notes on {job.company} yet. Research helps you tailor the cover note.</p>
            )}
          </Card>
        </div>

        <div className="space-y-6">
          <WorkflowPanel d={data} onChange={setData} />

          {app && (app.applied_date || app.approval_at) && (
            <Card title="Application record">
              <dl className="space-y-2.5 text-sm">
                {[
                  ["Approved", app.approval_at ? `${formatDateTime(app.approval_at)} — “${app.approval_note}”` : ""],
                  ["Applied", app.applied_date ? formatDate(app.applied_date) : ""],
                  ["Channel", app.channel],
                  ["Confirmation", app.submission_confirmation],
                  ["CV version", app.cv_version],
                  ["Follow up", app.follow_up_date ? formatDate(app.follow_up_date) : ""],
                ].filter(([, v]) => v).map(([k, v]) => (
                  <div key={k} className="flex gap-3">
                    <dt className="w-24 shrink-0 text-slate-400">{k}</dt>
                    <dd className="min-w-0 break-words text-slate-700">{v}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          )}

          <Card title={<span className="inline-flex items-center gap-1.5"><History className="size-4 text-slate-400" /> History</span>}>
            {data.history.length === 0 ? (
              <p className="text-sm text-slate-500">No status changes yet.</p>
            ) : (
              <ol className="relative space-y-4 border-l border-slate-200 pl-5">
                {data.history.map((h, i) => (
                  <li key={`${h.at}-${i}`} className="relative">
                    <span className="absolute -left-[25px] top-1 size-2.5 rounded-full bg-indigo-500 ring-4 ring-white" />
                    <p className="text-sm font-medium text-slate-800">{h.to_status}</p>
                    <p className="text-xs text-slate-400">{formatDateTime(h.at)}</p>
                    {h.note && <p className="mt-0.5 text-xs text-slate-500">{h.note}</p>}
                  </li>
                ))}
              </ol>
            )}
          </Card>

          {job.status === "New" && !data.evaluation && (
            <div className="flex gap-2 rounded-xl bg-indigo-50 p-4 text-xs text-indigo-900">
              <Sparkles className="size-4 shrink-0 text-indigo-500" />
              Tip: scoring jobs first helps you shortlist the strongest matches.
            </div>
          )}
        </div>
      </div>
    </>
  );
}
