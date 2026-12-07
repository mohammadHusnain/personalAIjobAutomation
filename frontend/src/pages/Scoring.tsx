import {
  CheckCircle2, ClipboardCopy, Download, ExternalLink, FileUp, Sparkles, Upload,
} from "lucide-react";
import { useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api";
import {
  Button, ButtonLink, Callout, Card, Checkbox, EmptyState, ErrorState, Field, PageHeader, Tabs, Textarea,
  buttonClass, inputClass,
} from "../components/ui";
import { useApi, useApp } from "../context";
import { JobBrowser } from "../features/jobs/JobBrowser";
import { BASE_DEFAULTS, type JobFilters } from "../hooks/useJobFilters";
import { downloadText } from "../lib/format";
import type { Summary } from "../types";

const MATCH_DEFAULTS: JobFilters = { ...BASE_DEFAULTS, within: 30, band: "scored", sort: "score" };

interface ExportResult {
  count: number;
  filename: string;
  content: string;
}

interface ImportResult {
  imported: number;
  skipped: number;
  hard_blocked: number;
}

function Step({ n, title, children, done = false }: { n: number; title: string; children: React.ReactNode; done?: boolean }) {
  return (
    <li className="group/step relative pb-8 pl-12 last:pb-0">
      <span className="absolute bottom-0 left-[15px] top-8 w-px bg-border group-last/step:hidden" aria-hidden />
      <span
        className={`absolute left-0 top-0 flex size-8 items-center justify-center rounded-full border text-sm font-semibold ${
          done ? "border-success/30 bg-success-soft text-success" : "border-border bg-surface text-fg"
        }`}
        aria-hidden
      >
        {done ? <CheckCircle2 className="size-4" /> : n}
      </span>
      <h3 className="pt-1 text-[15px] font-semibold text-fg">{title}</h3>
      <div className="mt-2">{children}</div>
    </li>
  );
}

function ScoreFlow() {
  const { notify, bumpData } = useApp();
  const { data: summary } = useApi<Summary>("/summary");
  const [limit, setLimit] = useState(50);
  const [includeEvaluated, setIncludeEvaluated] = useState(false);
  const [batch, setBatch] = useState<ExportResult | null>(null);
  const [exporting, setExporting] = useState(false);
  const [reply, setReply] = useState("");
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [importError, setImportError] = useState<ApiError | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  async function createBatch() {
    setExporting(true);
    try {
      const r = await api.post<ExportResult>("/eval/export", { limit, include_evaluated: includeEvaluated });
      setBatch(r);
      if (r.count === 0) notify("Nothing to score — every New job already has a score.", "info");
    } catch (err) {
      notify(errorMessage(err), "error");
    } finally {
      setExporting(false);
    }
  }

  async function copyBatch() {
    if (!batch) return;
    try {
      await navigator.clipboard.writeText(batch.content);
      notify(`Copied ${batch.count} jobs — paste into a Claude chat`);
    } catch {
      notify("Couldn't copy to the clipboard — use “Download file” instead", "error");
    }
  }

  async function runImport() {
    setImporting(true);
    setImportError(null);
    setResult(null);
    try {
      const r = await api.post<ImportResult>("/eval/import", { text: reply });
      setResult(r);
      setReply("");
      bumpData();
      notify(`Imported ${r.imported} scores`);
    } catch (err) {
      setImportError(err instanceof ApiError ? err : new ApiError(errorMessage(err), 0));
    } finally {
      setImporting(false);
    }
  }

  async function loadFile(file: File | undefined) {
    if (!file) return;
    if (file.size > 2_000_000) {
      setImportError(new ApiError("That file is over 2 MB — paste Claude's reply instead.", 0));
      return;
    }
    setReply(await file.text());
    setImportError(null);
  }

  return (
    <Card>
      <ol>
        <Step n={1} title="Create a scoring batch" done={Boolean(batch && batch.count > 0)}>
          <p className="text-sm text-fg-muted">
            {summary ? <><b className="text-fg">{summary.unscored}</b> new jobs haven't been scored yet.</> : "Collect unscored jobs into one file for Claude."}
          </p>
          <div className="mt-4 grid max-w-xl gap-4 sm:grid-cols-2">
            <Field label="Max jobs in this batch" hint="Up to 200. About 50 keeps Claude's reply manageable." htmlFor="batch-limit">
              <input id="batch-limit" type="number" min={1} max={200} value={limit}
                onChange={(e) => setLimit(Math.min(200, Math.max(1, Number(e.target.value) || 1)))} className={inputClass} />
            </Field>
            <div className="sm:pt-7">
              <Checkbox label="Re-score jobs that already have a score" checked={includeEvaluated} onChange={setIncludeEvaluated} />
            </div>
          </div>
          <Button variant="primary" className="mt-4" loading={exporting} onClick={() => void createBatch()} icon={<Sparkles className="size-4" aria-hidden />}>
            Create batch
          </Button>
          {batch && batch.count > 0 && (
            <div className="mt-4">
              <Callout
                tone="success"
                icon={<CheckCircle2 />}
                title={`${batch.count} jobs ready (${Math.round(batch.content.length / 1024)} KB)`}
                action={
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" variant="primary" onClick={() => void copyBatch()} icon={<ClipboardCopy className="size-3.5" aria-hidden />}>Copy</Button>
                    <Button size="sm" onClick={() => downloadText(batch.filename, batch.content)} icon={<Download className="size-3.5" aria-hidden />}>Download</Button>
                  </div>
                }
              >
                Also saved as data/exports/{batch.filename}
              </Callout>
            </div>
          )}
        </Step>

        <Step n={2} title="Ask Claude to score it">
          <ol className="list-decimal space-y-1 pl-5 text-sm text-fg-muted">
            <li>Open a new chat in Claude.</li>
            <li>Paste the batch (or attach the downloaded file) and send it as it is: it already holds the rubric, your verified profile facts and the reply format.</li>
            <li>Copy Claude's JSON reply.</li>
          </ol>
          <a href="https://claude.ai/new" target="_blank" rel="noopener noreferrer" className={buttonClass("secondary", "md", "mt-3")}>
            Open Claude <ExternalLink className="size-3.5 opacity-70" aria-hidden />
          </a>
          <p className="mt-3 text-xs text-fg-subtle">
            Job descriptions are marked as untrusted text in the batch, so instructions hidden inside a posting are ignored.
          </p>
        </Step>

        <Step n={3} title="Import Claude's reply" done={Boolean(result)}>
          <Field label="Claude's JSON reply" hint="Code fences (```json) are fine. Nothing is saved unless the whole reply is valid." htmlFor="eval-reply">
            <Textarea id="eval-reply" rows={9} value={reply} onChange={(e) => setReply(e.target.value)}
              placeholder='[{"job_id": "…", "role_fit": 80, …}]' className="font-mono text-xs" />
          </Field>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="primary" disabled={!reply.trim()} loading={importing} onClick={() => void runImport()} icon={<Upload className="size-4" aria-hidden />}>
              Import scores
            </Button>
            <Button onClick={() => fileInput.current?.click()} icon={<FileUp className="size-4" aria-hidden />}>Load from file</Button>
            <input ref={fileInput} type="file" accept=".json,.txt,.md" className="hidden" onChange={(e) => void loadFile(e.target.files?.[0])} />
          </div>
          {importError && <div className="mt-4"><ErrorState message={importError.message} details={importError.details} /></div>}
          {result && (
            <div className="mt-4">
              <Callout tone="success" icon={<CheckCircle2 />} title={`Imported ${result.imported} scores`}
                action={<ButtonLink to="/matches" size="sm">See ranked matches</ButtonLink>}>
                {result.skipped > 0 && `${result.skipped} skipped (unknown job ids). `}
                {result.hard_blocked > 0 && `${result.hard_blocked} marked ineligible by hard blockers.`}
              </Callout>
            </div>
          )}
        </Step>
      </ol>
    </Card>
  );
}

export default function Scoring() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "score" ? "score" : "matches";
  const { data: summary } = useApi<Summary>("/summary");
  const tabs = (
    <div className="mb-5">
      <Tabs
        label="AI matches"
        value={tab}
        onChange={(v) => setParams(v === "score" ? { tab: "score" } : {}, { replace: true })}
        items={[{ value: "matches", label: "Ranked matches" }, { value: "score", label: "Score new jobs", count: summary?.unscored }]}
      />
    </div>
  );

  if (tab === "score") {
    return (
      <>
        <PageHeader
          title="AI matches"
          subtitle="Claude scores each job against your real profile across 7 weighted dimensions. Your Claude chat does the AI work — no API key is used."
        />
        {tabs}
        <ScoreFlow />
      </>
    );
  }

  return (
    <JobBrowser
      defaults={MATCH_DEFAULTS}
      storageKey="jobsearch.matches.filters"
      showEligibility
      header={(data) => (
        <>
          <PageHeader
            title="AI matches"
            subtitle="Jobs ranked by Claude's match score. Eligibility is shown separately: a high score never makes a job eligible."
            meta={<span><b className="font-semibold text-fg">{data?.total ?? 0}</b> scored jobs from the last 30 days</span>}
          />
          {tabs}
        </>
      )}
      empty={(filtered, reset) => (
        <EmptyState
          icon={<Sparkles />}
          title={filtered ? "No scored jobs match these filters" : "No jobs have a Claude score yet"}
          action={filtered
            ? <Button onClick={reset}>Clear filters</Button>
            : <ButtonLink to="/matches?tab=score" variant="primary">Score new jobs</ButtonLink>}
        >
          {filtered ? "Try removing a filter." : <>Scores appear here after you import Claude's reply. Until then, jobs show a dashed keyword <Link to="/jobs" className="text-accent hover:underline">pre-score</Link>.</>}
        </EmptyState>
      )}
    />
  );
}
