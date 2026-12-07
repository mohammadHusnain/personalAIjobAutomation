import clsx from "clsx";
import { AlertTriangle, Briefcase, ChevronLeft, ChevronRight, Clock, Link2, MapPin, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  BandBadge, Button, Card, EmptyState, ErrorBox, Field, PageHeader, PostingButton, ScoreBadge, Spinner,
  StatusBadge, inputClass,
} from "../components/ui";
import { Modal } from "../components/Modal";
import { api, errorMessage } from "../api";
import { useApi, useApp } from "../context";
import { LOCATION_CLASS_LABELS, ROLE_FAMILY_LABELS, relativeDate, workModeLabel } from "../lib/format";
import { patchVisit, useRecordVisit } from "../lib/visits";
import type { AddJobResponse, JobListItem, JobsResponse, VisitInfo } from "../types";

const PAGE_SIZE = 25;

const WINDOWS = [
  { days: 1, label: "Last 24 hours" },
  { days: 7, label: "7 days" },
  { days: 14, label: "14 days" },
  { days: 21, label: "21 days" },
  { days: 30, label: "30 days" },
];

const EXPERIENCE = [
  { value: "", label: "0–2 years (all)" },
  { value: "0-1", label: "0–1 years" },
  { value: "1-2", label: "1–2 years" },
];

const VISITED = [
  { value: "", label: "Visited or not" },
  { value: "no", label: "Not visited" },
  { value: "yes", label: "Visited" },
];

// Filters live in the URL; the last set is kept for this browser tab so leaving Jobs and coming
// back from the sidebar restores them. Storage can be unavailable, so every access is guarded.
const FILTERS_KEY = "jobsearch.jobs.filters";

function savedFilters(): string | null {
  try {
    return sessionStorage.getItem(FILTERS_KEY) || null;
  } catch {
    return null;
  }
}

const SORTS = [
  { value: "score", label: "Best match" },
  { value: "posted", label: "Newest posted" },
  { value: "discovered", label: "Recently found" },
  { value: "company", label: "Company A–Z" },
];

export default function Jobs() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const [restore] = useState(() => (params.toString() ? null : savedFilters()));
  const restoring = Boolean(restore) && !params.toString();
  const [query, setQuery] = useState(
    params.get("q") ?? (restore ? new URLSearchParams(restore).get("q") : null) ?? "");
  const [page, setPage] = useState(0);

  useEffect(() => {
    if (restore) setParams(new URLSearchParams(restore), { replace: true });
  }, []);

  useEffect(() => {
    if (restoring) return;
    try {
      sessionStorage.setItem(FILTERS_KEY, params.toString());
    } catch {
      /* not remembered; filters still work */
    }
  }, [params, restoring]);

  const status = params.get("status") ?? "";
  const band = params.get("band") ?? "";
  const source = params.get("source") ?? "";
  const locationClass = params.get("location_class") ?? "";
  const roleFamily = params.get("role_family") ?? "";
  const experience = params.get("experience") ?? "";
  const visited = params.get("visited") ?? "";
  const sort = params.get("sort") ?? "score";
  const within = Number(params.get("within") ?? "1") || 1;
  const [adding, setAdding] = useState(false);
  const hideInactive = params.get("all") !== "1" && !status;

  useEffect(() => {
    const t = setTimeout(() => {
      if ((params.get("q") ?? "") !== query) update("q", query);
    }, 250);
    return () => clearTimeout(t);
  }, [query]);

  function update(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
    setPage(0);
  }

  const apiPath = useMemo(() => {
    const q = new URLSearchParams({ sort, posted_within: String(within), page: String(page + 1),
      page_size: String(PAGE_SIZE) });
    if (params.get("q")) q.set("q", params.get("q")!);
    if (status) q.set("status", status);
    if (band) q.set("band", band);
    if (source) q.set("source", source);
    if (locationClass) q.set("location_class", locationClass);
    if (roleFamily) q.set("role_family", roleFamily);
    if (experience) q.set("experience", experience);
    if (visited) q.set("visited", visited);
    if (hideInactive) q.set("hide_inactive", "1");
    return `/jobs?${q}`;
  }, [params, sort, status, band, source, locationClass, roleFamily, experience, visited, hideInactive, within, page]);

  const { data, setData, error, loading } = useApi<JobsResponse>(restoring ? null : apiPath);
  const applyVisit = useCallback((jobId: string, visit: VisitInfo) => {
    setData((d) => {
      if (!d) return d;
      const { items: next, delta } = patchVisit(d.items, jobId, visit);
      return { ...d, items: next, visited_count: d.visited_count + delta };
    });
  }, [setData]);
  const recordVisit = useRecordVisit(applyVisit);
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const visible = items;
  const sourceLabel = (j: JobListItem) => data?.source_labels?.[j.source] ?? j.source;
  const unverifiedView = status === "Unverified";
  const filtered = Boolean(params.get("q") || status || band || source || locationClass || roleFamily ||
    experience || visited || within !== 1 || sort !== "score");

  return (
    <>
      <PageHeader
        title="Jobs"
        subtitle="Frontend, backend, full-stack and product engineering roles (0–2 years) in Lahore or remote-from-Pakistan. Click a job for details, links and next steps."
        actions={
          <Button onClick={() => setAdding(true)} icon={<Link2 className="size-4" />}>
            Add job from link
          </Button>
        }
      />

      <div className="mb-3 flex flex-wrap items-center gap-2" role="radiogroup" aria-label="Posted within">
        <Clock className="size-4 text-slate-400" aria-hidden />
        {WINDOWS.map((w) => (
          <button
            key={w.days}
            role="radio"
            aria-checked={within === w.days}
            disabled={unverifiedView}
            onClick={() => update("within", w.days === 1 ? "" : String(w.days))}
            className={clsx(
              "rounded-md px-2.5 py-1 text-xs font-medium ring-1 ring-inset transition-colors disabled:opacity-40",
              within === w.days && !unverifiedView
                ? "bg-slate-900 text-white ring-slate-900"
                : "bg-white text-slate-600 ring-slate-200 hover:bg-slate-50",
            )}
          >
            {w.label}
          </button>
        ))}
        <span className="text-xs text-slate-400">
          {unverifiedView ? "Date filter off: these jobs need a manual check" : "by posting date · never older than 30 days"}
        </span>
      </div>

      <div className="mb-4 flex flex-wrap gap-2" role="tablist" aria-label="Location">
        {[["", "All eligible"], ...Object.entries(LOCATION_CLASS_LABELS)].map(([value, label]) => (
          <button
            key={value}
            role="tab"
            aria-selected={locationClass === value && status !== "Unverified"}
            onClick={() => {
              const next = new URLSearchParams(params);
              if (value) next.set("location_class", value); else next.delete("location_class");
              if (status === "Unverified") next.delete("status");
              setParams(next, { replace: true });
              setPage(0);
            }}
            className={clsx(
              "rounded-full px-3 py-1 text-sm font-medium ring-1 ring-inset transition-colors",
              locationClass === value && status !== "Unverified"
                ? "bg-indigo-600 text-white ring-indigo-600"
                : "bg-white text-slate-600 ring-slate-200 hover:bg-slate-50",
            )}
          >
            {label}
          </button>
        ))}
        <button
          role="tab"
          aria-selected={status === "Unverified"}
          onClick={() => {
            const next = new URLSearchParams(params);
            next.delete("location_class");
            if (status === "Unverified") next.delete("status"); else next.set("status", "Unverified");
            setParams(next, { replace: true });
            setPage(0);
          }}
          title="Jobs whose location eligibility, experience or duties couldn't be confirmed. Kept out of the main list."
          className={clsx(
            "rounded-full px-3 py-1 text-sm font-medium ring-1 ring-inset transition-colors",
            status === "Unverified"
              ? "bg-amber-500 text-white ring-amber-500"
              : "bg-white text-amber-700 ring-amber-200 hover:bg-amber-50",
          )}
        >
          Needs check
        </button>
      </div>

      <div className="mb-4 flex flex-wrap gap-2" role="radiogroup" aria-label="Role category">
        {[["", "All roles"], ...Object.entries(ROLE_FAMILY_LABELS)].map(([value, label]) => (
          <button
            key={value}
            role="radio"
            aria-checked={roleFamily === value}
            onClick={() => update("role_family", value)}
            className={clsx(
              "rounded-md px-2.5 py-1 text-xs font-medium ring-1 ring-inset transition-colors",
              roleFamily === value
                ? "bg-slate-900 text-white ring-slate-900"
                : "bg-white text-slate-600 ring-slate-200 hover:bg-slate-50",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      <Card padded={false}>
        <div className="grid gap-3 border-b border-slate-100 p-4 md:grid-cols-12">
          <div className="relative md:col-span-4">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search title, company, location…"
              aria-label="Search jobs"
              className={clsx(inputClass, "pl-9")}
            />
          </div>
          <select aria-label="Status" value={status} onChange={(e) => update("status", e.target.value)} className={clsx(inputClass, "md:col-span-2")}>
            <option value="">All statuses</option>
            {data?.statuses.map((s) => <option key={s}>{s}</option>)}
          </select>
          <select aria-label="Fit band" value={band} onChange={(e) => update("band", e.target.value)} className={clsx(inputClass, "md:col-span-2")}>
            <option value="">All fit bands</option>
            {data?.bands.map((b) => <option key={b}>{b}</option>)}
            <option value="unscored">Not scored yet</option>
          </select>
          <select aria-label="Source" value={source} onChange={(e) => update("source", e.target.value)} className={clsx(inputClass, "md:col-span-2")}>
            <option value="">All sources</option>
            {data?.sources.map((s) => <option key={s} value={s}>{data.source_labels?.[s] ?? s}</option>)}
          </select>
          <select aria-label="Sort" value={sort} onChange={(e) => update("sort", e.target.value === "score" ? "" : e.target.value)} className={clsx(inputClass, "md:col-span-2")}>
            {SORTS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
          <select aria-label="Experience required" value={experience} onChange={(e) => update("experience", e.target.value)} className={clsx(inputClass, "md:col-span-3")}>
            {EXPERIENCE.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
          </select>
          <select aria-label="Visited" value={visited} onChange={(e) => update("visited", e.target.value)} className={clsx(inputClass, "md:col-span-3")}>
            {VISITED.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
          </select>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs text-slate-500">
          <span>
            {loading && !data ? "Loading…" : (
              <>
                <b className="font-semibold text-slate-700">{total} job{total === 1 ? "" : "s"}</b>
                {` · ${data?.new_count ?? 0} found in the last 24h · ${data?.visited_count ?? 0} visited`}
              </>
            )}
            {hideInactive && " · hiding unverified, closed and withdrawn"}
          </span>
          <div className="flex items-center gap-3">
            {!status && (
              <label className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={!hideInactive}
                  onChange={(e) => update("all", e.target.checked ? "1" : "")}
                  className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                />
                Show inactive jobs
              </label>
            )}
            {filtered && (
              <button
                className="font-medium text-indigo-600 hover:text-indigo-800"
                onClick={() => {
                  setQuery("");
                  setParams(new URLSearchParams(), { replace: true });
                  setPage(0);
                }}
              >
                Clear filters
              </button>
            )}
          </div>
        </div>

        {error && <div className="p-4"><ErrorBox message={error} /></div>}
        {loading && !data ? (
          <Spinner />
        ) : items.length === 0 ? (
          <EmptyState
            icon={<Briefcase className="size-10" />}
            title={filtered ? "No jobs match these filters" : within === 1 && !unverifiedView ? "No new matching jobs in the last 24 hours" : "No jobs in this period"}
          >
            {filtered
              ? "Try clearing a filter."
              : within < 30
                ? "Try a longer period above, or “Refresh jobs” in the sidebar."
                : "Use “Refresh jobs” in the sidebar to fetch jobs."}
          </EmptyState>
        ) : (
          <ul className="divide-y divide-slate-100 border-t border-slate-100">
            {visible.map((j) => (
              <li
                key={j.job_id}
                onClick={() => navigate(`/jobs/${j.job_id}`)}
                onKeyDown={(e) => e.key === "Enter" && navigate(`/jobs/${j.job_id}`)}
                tabIndex={0}
                role="link"
                aria-label={`${j.title} at ${j.company}`}
                className="focus-ring flex cursor-pointer items-center gap-4 px-4 py-3.5 transition-colors hover:bg-slate-50"
              >
                <ScoreBadge score={j.score} preScore={j.pre_score} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <p className="truncate font-medium text-slate-900">{j.title}</p>
                    {j.blockers.length > 0 && (
                      <span title={j.blockers.join("\n")} className="shrink-0 text-rose-500">
                        <AlertTriangle className="size-4" aria-label="Has hard blockers" />
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-sm text-slate-500">
                    <span className="font-medium text-slate-600">{j.company}</span>
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="size-3.5" /> {j.location || "Unknown"}
                    </span>
                    {j.work_mode && !j.location_class && <span>· {workModeLabel(j.work_mode)}</span>}
                    {j.experience_range && <span>· {j.experience_range}</span>}
                  </p>
                  {(j.location_class || j.role_family || j.is_new) && (
                    <p className="mt-1 flex flex-wrap gap-1.5">
                      {j.is_new && (
                        <span title="First found in the last 24 hours" className="rounded bg-amber-100 px-1.5 py-0.5 text-[11px] font-semibold text-amber-800">
                          Just found
                        </span>
                      )}
                      {j.role_family && (
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-medium text-slate-600">
                          {ROLE_FAMILY_LABELS[j.role_family] ?? j.role_family}
                        </span>
                      )}
                      {j.location_class && (
                        <span
                          className={clsx(
                            "rounded px-1.5 py-0.5 text-[11px] font-medium",
                            j.location_class === "lahore_hybrid" ? "bg-violet-50 text-violet-700"
                              : j.location_class === "remote_pk" ? "bg-sky-50 text-sky-700"
                              : "bg-emerald-50 text-emerald-700",
                          )}
                        >
                          {LOCATION_CLASS_LABELS[j.location_class] ?? j.location_class}
                        </span>
                      )}
                    </p>
                  )}
                  <p className="mt-1.5 flex items-center gap-2 text-xs text-slate-500 md:hidden">
                    <span>{j.posted_at ? `Posted ${relativeDate(j.posted_at)}` : "Post date unknown"} · via {sourceLabel(j)}</span>
                  </p>
                  <div className="mt-2 sm:hidden">
                    <PostingButton href={j.official_job_url || j.application_url} visit={j} onOpen={() => void recordVisit(j.job_id, j)} />
                  </div>
                </div>
                <div className="hidden w-36 shrink-0 text-right text-xs text-slate-500 md:block">
                  <p title={j.posted_precision === "date" ? "The source gives only a date (counted from 00:00)" : undefined}>
                    {j.posted_at ? `Posted ${relativeDate(j.posted_at)}` : "Post date unknown"}
                    {j.posted_precision === "date" && <span className="ml-1 rounded bg-slate-100 px-1 text-[10px] text-slate-500">date only</span>}
                  </p>
                  <p className="text-slate-400">via {sourceLabel(j)}</p>
                </div>
                <div className="hidden w-40 flex-col items-end gap-1 sm:flex">
                  <StatusBadge status={j.status} />
                  <BandBadge band={j.band} />
                </div>
                <div className="hidden w-24 shrink-0 justify-end sm:flex">
                  <PostingButton href={j.official_job_url || j.application_url} visit={j} onOpen={() => void recordVisit(j.job_id, j)} />
                </div>
              </li>
            ))}
          </ul>
        )}

        {pages > 1 && (
          <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3 text-sm text-slate-600">
            <span>Page {page + 1} of {pages}</span>
            <div className="flex gap-2">
              <Button size="sm" disabled={page === 0} onClick={() => setPage(page - 1)} icon={<ChevronLeft className="size-4" />}>
                Previous
              </Button>
              <Button size="sm" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>
                Next <ChevronRight className="size-4" />
              </Button>
            </div>
          </div>
        )}
      </Card>

      <AddJobModal open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

const EMPTY_FORM = { url: "", title: "", company: "", location: "Lahore", work_mode: "onsite", experience: "", posted: "", description: "" };

function AddJobModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { notify, bumpData } = useApp();
  const navigate = useNavigate();
  const [form, setForm] = useState(EMPTY_FORM);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (key: keyof typeof EMPTY_FORM) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const res = await api.post<AddJobResponse>("/jobs/manual", form);
      bumpData();
      if (!res.created) notify("Already tracked — opening it");
      else if (res.decision === "eligible") notify("Job added");
      else notify(`Added as ${res.status}: ${res.reasons.join("; ")}`, "info");
      setForm(EMPTY_FORM);
      onClose();
      navigate(`/jobs/${res.job_id}`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      title="Add job from link"
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" loading={saving} onClick={() => void save()}>Add job</Button>
        </>
      }
    >
      <p className="mb-4 text-sm text-slate-600">
        For LinkedIn, Indeed or any careers page. The link is saved, never opened by the app — copy the
        details from the posting. The same role, location, experience and date rules apply.
      </p>
      {error && <div className="mb-3"><ErrorBox message={error} /></div>}
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2"><Field label="Job link"><input className={inputClass} value={form.url} onChange={set("url")} placeholder="https://www.linkedin.com/jobs/view/…" /></Field></div>
        <Field label="Job title"><input className={inputClass} value={form.title} onChange={set("title")} /></Field>
        <Field label="Company"><input className={inputClass} value={form.company} onChange={set("company")} /></Field>
        <Field label="Location"><input className={inputClass} value={form.location} onChange={set("location")} /></Field>
        <Field label="Work mode">
          <select className={inputClass} value={form.work_mode} onChange={set("work_mode")}>
            <option value="onsite">Onsite</option>
            <option value="hybrid">Hybrid</option>
            <option value="remote">Remote</option>
          </select>
        </Field>
        <Field label="Experience required" hint="e.g. 0-1 years, Entry level"><input className={inputClass} value={form.experience} onChange={set("experience")} /></Field>
        <Field label="Posted on" hint="Without a date the job goes to “Needs check”"><input type="date" className={inputClass} value={form.posted} onChange={set("posted")} /></Field>
        <div className="sm:col-span-2">
          <Field label="Description (optional)"><textarea rows={4} className={inputClass} value={form.description} onChange={set("description")} /></Field>
        </div>
      </div>
    </Modal>
  );
}