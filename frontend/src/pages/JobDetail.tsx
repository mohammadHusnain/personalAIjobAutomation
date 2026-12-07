import clsx from "clsx";
import {
  AlertTriangle, ArrowLeft, Bookmark, CalendarDays, Check, ClipboardCopy, Clock, ExternalLink, Eye, FileText,
  GitCompareArrows, History, Info, MapPin, Send, ShieldCheck, Sparkles, Wallet,
} from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api";
import { Modal } from "../components/Modal";
import {
  Badge, BandBadge, Button, ButtonLink, Card, CompanyMark, DetailList, EligibilityBadge, ErrorBox, ErrorState,
  ExternalLinkButton, Eyebrow, Field, Meter, PageSkeleton, PostingButton, SaveToggle, ScoreRing, StatusBadge,
  inputClass,
} from "../components/ui";
import { useApi, useApp } from "../context";
import {
  LOCATION_CLASS_LABELS, ROLE_FAMILY_LABELS, formatDate, formatDateTime, relativeDate, relativeTime, safeUrl,
  workModeLabel,
} from "../lib/format";
import { NOT_VISITED, useJobActions, type JobPatch } from "../lib/visits";
import type { JobDetail as Detail } from "../types";

function Meta({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return <span className="inline-flex items-center gap-1.5">{icon}{children}</span>;
}

/** Eligibility (hard rules) and match (Claude's score) side by side, never merged. */
function FitCard({ d }: { d: Detail }) {
  const ev = d.evaluation;
  const job = d.job;
  const ineligible = job.status === "Ineligible" || d.blockers.length > 0;
  return (
    <Card title="Eligibility and match">
      <div className="grid grid-cols-1 gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <div>
          <Eyebrow>Eligibility · your hard rules</Eyebrow>
          <div className="mt-2"><EligibilityBadge status={job.status} blockers={d.blockers} /></div>
          <p className="mt-2 text-sm text-fg-muted">
            {ineligible && d.blockers.length
              ? "Fails: " + d.blockers.join("; ")
              : job.eligibility_reason
                ? job.eligibility_reason.charAt(0).toUpperCase() + job.eligibility_reason.slice(1) + "."
                : "Checked against role, 0–2 years, location and posting date."}
          </p>
          <ul className="mt-3 space-y-1 text-xs text-fg-subtle">
            {job.role_family && <li>Role: {ROLE_FAMILY_LABELS[job.role_family] ?? job.role_family}</li>}
            {job.country_eligibility && <li>Location: {LOCATION_CLASS_LABELS[job.country_eligibility] ?? job.country_eligibility}</li>}
            <li>Experience asked: {job.experience_range || (job.experience_months != null ? `${job.experience_months} months` : "not stated")}</li>
          </ul>
          <p className="mt-3 text-[11px] text-fg-subtle">A high match score never overrides these rules.</p>
        </div>

        <div className="md:border-l md:border-border md:pl-6">
          <Eyebrow>Match · scored by Claude</Eyebrow>
          {ev ? (
            <>
              <div className="mt-3 flex items-center gap-4">
                <ScoreRing score={ev.total_score} size="lg" />
                <div>
                  <BandBadge band={ev.fit_band} />
                  <p className="mt-1 text-xs text-fg-subtle">Scored {relativeDate(ev.evaluated_at)}</p>
                </div>
              </div>
              <div className="mt-4 space-y-2.5">
                {ev.dimensions.map((dim) => <Meter key={dim.key} label={dim.label} value={dim.score} />)}
              </div>
            </>
          ) : (
            <div className="mt-3 flex items-start gap-4">
              <ScoreRing score={null} preScore={d.pre_score} size="lg" />
              <div className="text-sm text-fg-muted">
                <p className="font-medium text-fg">Not scored by Claude yet</p>
                <p className="mt-1">
                  The dashed ring is a keyword pre-score ({Math.round(d.pre_score)}/100), not an AI score.
                </p>
                <ButtonLink to="/matches?tab=score" size="sm" variant="tertiary" className="mt-2 -ml-2.5" icon={<Sparkles className="size-3.5" />}>
                  Score jobs with Claude
                </ButtonLink>
              </div>
            </div>
          )}
        </div>
      </div>
      {ev && (ev.rationale || ev.missing_requirements || ev.next_action) && (
        <dl className="mt-6 grid grid-cols-1 gap-4 border-t border-border pt-4 text-sm sm:grid-cols-3">
          {ev.rationale && (
            <div className="sm:col-span-3">
              <dt className="text-xs font-medium text-fg-subtle">Why this score</dt>
              <dd className="mt-0.5 text-fg">{ev.rationale}</dd>
            </div>
          )}
          {ev.missing_requirements && (
            <div className="sm:col-span-2">
              <dt className="text-xs font-medium text-fg-subtle">Gaps</dt>
              <dd className="mt-0.5 text-fg">{ev.missing_requirements}</dd>
            </div>
          )}
          {ev.next_action && (
            <div>
              <dt className="text-xs font-medium text-fg-subtle">Suggested next step</dt>
              <dd className="mt-0.5 text-fg">{ev.next_action}</dd>
            </div>
          )}
        </dl>
      )}
    </Card>
  );
}

const STEPS = ["Shortlist", "Prepare pack", "Approve", "Apply & record"];

function stepIndex(status: string): number {
  if (["New", "Unverified", "Ineligible"].includes(status)) return 0;
  if (status === "Shortlisted") return 1;
  if (status === "Preparing") return 2;
  if (status === "Approved" || status === "Submission unconfirmed") return 3;
  return 4;
}

const DESTRUCTIVE = new Set(["Withdrawn", "Closed", "Rejected", "Ineligible", "Duplicate"]);


function Stepper({ status }: { status: string }) {
  const current = stepIndex(status);
  return (
    <ol className="mb-5 grid grid-cols-4 gap-1.5">
      {STEPS.map((label, i) => (
        <li key={label} className="text-center">
          <div className={clsx("mx-auto h-1.5 rounded-full", i < current ? "bg-success" : i === current ? "bg-primary" : "bg-border")} />
          <p className={clsx("mt-1.5 text-[11px] font-medium", i === current ? "text-accent" : i < current ? "text-success" : "text-fg-subtle")}>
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
          <p className="text-sm text-fg-muted">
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
          <p className="text-sm text-fg-muted">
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
          <div className="rounded-lg bg-accent-soft p-3 text-xs text-accent">
            <p className="font-medium">1. Draft your cover note</p>
            <p className="mt-0.5 text-fg-muted">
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
          <div className="space-y-3 rounded-lg border border-border p-3">
            <p className="flex items-center gap-1.5 text-sm font-medium text-fg">
              <ShieldCheck className="size-4 text-accent" /> 3. Approve (checkpoint 1)
            </p>
            {!d.pack.cover_note_ready && (
              <p className="text-xs text-warning">Save a real cover note first — approval stays locked until then.</p>
            )}
            <Field label="What did you verify?">
              <input value={approvalNote} onChange={(e) => setApprovalNote(e.target.value)} placeholder="e.g. All claims match my profile" className={inputClass} />
            </Field>
            <label className="flex items-start gap-2 text-xs text-fg-muted">
              <input type="checkbox" checked={verified} onChange={(e) => setVerified(e.target.checked)} className="mt-0.5 size-4 rounded accent-[var(--primary)]" />
              I've checked every claim against my real experience. Nothing is invented or inflated.
            </label>
            <Button
              variant="primary"
              className="w-full "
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
            <div className="rounded-lg bg-success-soft p-3 text-sm text-success">
              <p className="font-medium">Approved — ready to apply</p>
              <p className="mt-0.5 text-xs text-fg-muted">
                Open the company's application page and submit it yourself. This app never submits anything.
              </p>
              {applyUrl ? (
                <a
                  href={applyUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="focus-ring mt-3 inline-flex w-full items-center justify-center gap-2 rounded-control bg-emerald-700 px-3.5 py-2 text-sm font-medium text-white shadow-card hover:bg-emerald-800"
                >
                  Open application page <ExternalLink className="size-4" />
                </a>
              ) : (
                <p className="mt-2 text-xs text-warning">No application link was found for this job. Search the company's careers page.</p>
              )}
            </div>
          )}
          {unconfirmed && (
            <div className="rounded-lg bg-warning-soft p-3 text-xs text-warning">
              You reported submitting this, but there's no confirmation yet, so it is <b>not</b> marked Applied.
              Add the confirmation when you get it.
            </div>
          )}
          <p className="text-sm font-medium text-fg">{unconfirmed ? "Add confirmation" : "After you submit — record it (checkpoint 2)"}</p>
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
        <p className="text-sm text-fg-muted">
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
        <div className="mt-5 border-t border-border pt-4">
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-fg-subtle">Update status</p>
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
        <p className="mb-3 text-sm text-fg-muted">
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
  const { data, setData, error, loading, reload } = useApi<Detail>(`/jobs/${jobId}`);
  const apply = useCallback((_id: string, patch: JobPatch) => {
    setData((d) => {
      if (!d) return d;
      const visit = { ...d.visit, ...Object.fromEntries(Object.entries(patch).filter(([k]) => k in NOT_VISITED)) };
      return { ...d, visit, saved_at: "saved" in patch ? (patch.saved ? patch.saved_at ?? d.saved_at : "") : d.saved_at };
    });
  }, [setData]);
  const { recordVisit, toggleSave } = useJobActions(apply);
  const [showFull, setShowFull] = useState(false);

  if (loading && !data) return <PageSkeleton />;
  if (error && !data) {
    return (
      <>
        <BackLink />
        <ErrorState message={error} onRetry={reload} />
      </>
    );
  }
  if (!data) return null;
  const { job, application: app } = data;
  const visit = data.visit ?? NOT_VISITED;
  const saved = Boolean(data.saved_at);
  const description = job.description_summary;
  const long = description.length > 900;
  const posted = job.posted_at || job.posted_date;

  return (
    <>
      <BackLink />

      <header className="mb-6 rounded-card border border-border bg-surface p-5 shadow-card sm:p-6">
        <div className="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
          <div className="flex min-w-0 gap-4">
            <CompanyMark name={job.company} size="lg" />
            <div className="min-w-0">
              <div className="mb-2 flex flex-wrap items-center gap-1.5">
                <EligibilityBadge status={job.status} blockers={data.blockers} />
                {!["New", "Unverified", "Ineligible"].includes(job.status) && <StatusBadge status={job.status} />}
                {visit.visited && <Badge icon={Eye}>Visited</Badge>}
                {saved && <Badge tone="saved" icon={Bookmark}>Saved</Badge>}
              </div>
              <h1 className="font-display text-xl font-semibold tracking-tight text-fg sm:text-2xl">{job.title}</h1>
              <p className="mt-1 text-[15px] font-medium text-fg-muted">{job.company}</p>
              <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[13px] text-fg-muted">
                <Meta icon={<MapPin className="size-4 text-fg-subtle" aria-hidden />}>
                  {job.location || "Location unknown"}{job.work_mode && ` · ${workModeLabel(job.work_mode)}`}
                </Meta>
                <Meta icon={<CalendarDays className="size-4 text-fg-subtle" aria-hidden />}>
                  {posted ? `Posted ${relativeDate(posted)}` : `Found ${relativeDate(job.discovered_at)}`}
                  {job.posted_precision === "date" && <span className="ml-1 text-fg-subtle">(date only)</span>}
                </Meta>
                {job.experience_range && <Meta icon={<Clock className="size-4 text-fg-subtle" aria-hidden />}>{job.experience_range}</Meta>}
                {job.salary && <Meta icon={<Wallet className="size-4 text-fg-subtle" aria-hidden />}>{job.salary}</Meta>}
              </div>
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            <SaveToggle saved={saved} withLabel size="md" onToggle={() => void toggleSave(job.job_id, { saved, saved_at: data.saved_at })} />
            {job.application_url && job.application_url !== job.official_job_url && (
              <ExternalLinkButton href={job.application_url}>Application page</ExternalLinkButton>
            )}
            <PostingButton size="md" href={job.official_job_url || job.application_url} visit={visit}
              onOpen={() => void recordVisit(job.job_id, visit)} />
          </div>
        </div>
      </header>

      {data.blockers.length > 0 && (
        <div role="alert" className="mb-6 flex gap-3 rounded-card border border-danger/25 bg-danger-soft p-4 text-sm text-danger">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
          <div>
            <p className="font-medium">Likely not a fit for your criteria</p>
            <ul className="mt-1 list-disc pl-5 text-fg-muted">
              {data.blockers.map((b) => <li key={b}>{b}</li>)}
            </ul>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="min-w-0 space-y-6 lg:col-span-2">
          <FitCard d={data} />

          <Card title="Job description">
            {description ? (
              <>
                <p className={clsx("whitespace-pre-line text-sm leading-relaxed text-fg", !showFull && long && "line-clamp-[14]")}>
                  {description}
                </p>
                {long && (
                  <button onClick={() => setShowFull(!showFull)} className="focus-ring mt-2 rounded text-sm font-medium text-accent hover:underline" aria-expanded={showFull}>
                    {showFull ? "Show less" : "Show the full text"}
                  </button>
                )}
                <p className="mt-4 flex items-center gap-1.5 text-xs text-fg-subtle">
                  <Info className="size-3.5" aria-hidden /> Text captured from the source. Open the posting for the current version.
                </p>
              </>
            ) : (
              <p className="text-sm text-fg-muted">The source didn't include a description. Open the job posting to read it.</p>
            )}
          </Card>

          <Card title="Details">
            <DetailList
              items={[
                ["Experience", job.experience_range || "Not stated"],
                ["Salary", job.salary || "Not stated"],
                ["Work mode", workModeLabel(job.work_mode) || "Not stated"],
                ["Skills listed by the source", job.key_skills],
                ["Posted", posted ? formatDateTime(posted) : "Unknown"],
                ["First found", formatDateTime(job.discovered_at)],
                ["Last checked at the source", job.last_verified_at ? relativeTime(job.last_verified_at) : ""],
                ["Source", job.source],
              ]}
            />
          </Card>

          {data.changes.length > 0 && (
            <Card title={<span className="inline-flex items-center gap-1.5"><GitCompareArrows className="size-4 text-fg-subtle" aria-hidden /> Changed at the source</span>}>
              <ul className="space-y-3 text-sm">
                {data.changes.slice(0, 12).map((c, i) => (
                  <li key={`${c.field}-${i}`}>
                    <p className="text-xs text-fg-subtle">{c.field.replace(/_/g, " ")} · {formatDateTime(c.changed_at)}</p>
                    <p className="mt-0.5 break-words text-fg"><span className="text-fg-subtle line-through">{changeValue(c.field, c.old_value)}</span> → {changeValue(c.field, c.new_value)}</p>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          <Card
            title="Company research"
            actions={
              <Link to={`/companies?edit=${encodeURIComponent(job.company)}`} className="text-xs font-medium text-accent hover:underline">
                {data.company ? "Edit notes" : "Add research"}
              </Link>
            }
          >
            {data.company ? (
              <DetailList
                items={[
                  ["Industry", data.company.product_industry],
                  ["Location", data.company.location],
                  ["Website", safeUrl(data.company.website)
                    ? <a className="text-accent hover:underline" href={safeUrl(data.company.website)!} target="_blank" rel="noopener noreferrer">{data.company.website}</a>
                    : ""],
                  ["Careers", safeUrl(data.company.careers_url)
                    ? <a className="text-accent hover:underline" href={safeUrl(data.company.careers_url)!} target="_blank" rel="noopener noreferrer">Careers page</a>
                    : ""],
                  ["Notes", data.company.research_notes ? <span className="whitespace-pre-line">{data.company.research_notes}</span> : ""],
                ]}
              />
            ) : (
              <p className="text-sm text-fg-muted">No notes on {job.company} yet. Research helps you tailor the cover note.</p>
            )}
          </Card>
        </div>

        <div className="min-w-0 space-y-6">
          <WorkflowPanel d={data} onChange={setData} />

          <Card title="Your activity">
            <dl className="space-y-2.5 text-sm">
              <div className="flex justify-between gap-3">
                <dt className="text-fg-muted">Posting opened</dt>
                <dd className="text-right text-fg">
                  {visit.visited ? `${visit.visit_count === 1 ? "once" : `${visit.visit_count} times`}` : "Not yet"}
                </dd>
              </div>
              {visit.visited && (
                <>
                  <div className="flex justify-between gap-3"><dt className="text-fg-muted">First</dt><dd className="text-fg">{formatDateTime(visit.first_visited_at)}</dd></div>
                  <div className="flex justify-between gap-3"><dt className="text-fg-muted">Last</dt><dd className="text-fg">{formatDateTime(visit.last_visited_at)}</dd></div>
                </>
              )}
              <div className="flex justify-between gap-3">
                <dt className="text-fg-muted">Saved</dt>
                <dd className="text-fg">{saved ? formatDateTime(data.saved_at) : "No"}</dd>
              </div>
            </dl>
            <p className="mt-3 text-[11px] text-fg-subtle">Opening or saving a job never changes its application status.</p>
          </Card>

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
                    <dt className="w-24 shrink-0 text-fg-muted">{k}</dt>
                    <dd className="min-w-0 break-words text-fg">{v}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          )}

          <Card title={<span className="inline-flex items-center gap-1.5"><History className="size-4 text-fg-subtle" aria-hidden /> Status history</span>}>
            {data.history.length === 0 ? (
              <p className="text-sm text-fg-muted">No status changes yet.</p>
            ) : (
              <ol className="relative space-y-4 border-l border-border pl-5">
                {data.history.map((h, i) => (
                  <li key={`${h.at}-${i}`} className="relative">
                    <span className="absolute -left-[25px] top-1 size-2.5 rounded-full bg-primary ring-4 ring-surface" />
                    <p className="text-sm font-medium text-fg">{h.to_status}</p>
                    <p className="text-xs text-fg-subtle">{formatDateTime(h.at)}</p>
                    {h.note && <p className="mt-0.5 text-xs text-fg-muted">{h.note}</p>}
                  </li>
                ))}
              </ol>
            )}
          </Card>

          <Card title="Seen on">
            <ul className="space-y-2 text-sm">
              {(data.sources.length ? data.sources : [{ source: job.source, source_url: job.source_url, discovered_at: job.discovered_at }]).map((s) => (
                <li key={`${s.source}-${s.source_url}`} className="flex items-center justify-between gap-3">
                  <span className="font-medium capitalize text-fg">{s.source}</span>
                  {safeUrl(s.source_url) ? (
                    <a href={safeUrl(s.source_url)!} target="_blank" rel="noopener noreferrer" className="inline-flex min-w-0 items-center gap-1 truncate text-accent hover:underline">
                      <span className="truncate">{s.source_url.replace(/^https?:\/\//, "")}</span> <ExternalLink className="size-3.5 shrink-0" aria-hidden />
                    </a>
                  ) : (
                    <span className="text-fg-subtle">no link</span>
                  )}
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
    </>
  );
}

function changeValue(field: string, value: string): string {
  if (!value) return "—";
  return /_at$/.test(field) && !Number.isNaN(Date.parse(value)) ? formatDateTime(value) : value;
}

function BackLink() {
  return (
    <Link to="/jobs" className="focus-ring mb-4 inline-flex items-center gap-1 rounded text-sm text-fg-muted hover:text-fg">
      <ArrowLeft className="size-4" aria-hidden /> Discover
    </Link>
  );
}
