import { CheckCircle2, ClipboardCopy, Download, ExternalLink, FileUp, Sparkles, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api";
import { Button, Card, ErrorBox, Field, PageHeader, inputClass } from "../components/ui";
import { useApi, useApp } from "../context";
import { downloadText } from "../lib/format";
import type { Summary } from "../types";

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

function StepNumber({ n }: { n: number }) {
  return (
    <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-indigo-600 text-sm font-semibold text-white">
      {n}
    </span>
  );
}

export default function Scoring() {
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
    await navigator.clipboard.writeText(batch.content);
    notify(`Copied ${batch.count} jobs — paste into a Claude chat`);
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
    setReply(await file.text());
    setImportError(null);
  }

  return (
    <>
      <PageHeader
        title="Scoring"
        subtitle="Claude scores each job against your real profile across 7 weighted dimensions. Your subscription chat does the AI work — no API key needed."
      />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title={<span className="flex items-center gap-2.5"><StepNumber n={1} /> Create a scoring batch</span>}>
          <p className="text-sm text-slate-600">
            {summary ? (
              <><b className="text-slate-900">{summary.unscored}</b> new jobs haven't been scored yet.</>
            ) : "Collect unscored jobs into one file for Claude."}
          </p>
          <div className="mt-4 grid grid-cols-2 gap-3">
            <Field label="Max jobs in this batch" hint="Up to 200. ~50 keeps Claude's reply manageable.">
              <input type="number" min={1} max={200} value={limit} onChange={(e) => setLimit(Math.min(200, Math.max(1, Number(e.target.value) || 1)))} className={inputClass} />
            </Field>
            <label className="mt-6 flex items-start gap-2 text-sm text-slate-600">
              <input type="checkbox" checked={includeEvaluated} onChange={(e) => setIncludeEvaluated(e.target.checked)} className="mt-0.5 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500" />
              Re-score jobs that already have a score
            </label>
          </div>
          <Button variant="primary" className="mt-4" loading={exporting} onClick={() => void createBatch()} icon={<Sparkles className="size-4" />}>
            Create batch
          </Button>

          {batch && batch.count > 0 && (
            <div className="mt-5 rounded-lg border border-emerald-200 bg-emerald-50 p-4">
              <p className="flex items-center gap-2 text-sm font-medium text-emerald-900">
                <CheckCircle2 className="size-4" /> {batch.count} jobs ready ({Math.round(batch.content.length / 1024)} KB)
              </p>
              <p className="mt-1 text-xs text-emerald-800">Saved as data/exports/{batch.filename}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" variant="success" onClick={() => void copyBatch()} icon={<ClipboardCopy className="size-3.5" />}>
                  Copy to clipboard
                </Button>
                <Button size="sm" onClick={() => downloadText(batch.filename, batch.content)} icon={<Download className="size-3.5" />}>
                  Download file
                </Button>
              </div>
            </div>
          )}
        </Card>

        <Card title={<span className="flex items-center gap-2.5"><StepNumber n={2} /> Ask Claude to score it</span>}>
          <ol className="list-decimal space-y-2 pl-5 text-sm text-slate-600">
            <li>Open a new chat in Claude.</li>
            <li>Paste the batch (or attach the downloaded file).</li>
            <li>
              Send it as-is: the file already contains the scoring rubric, your profile facts, and the exact reply
              format.
            </li>
            <li>Copy Claude's JSON reply.</li>
          </ol>
          <a
            href="https://claude.ai/new"
            target="_blank"
            rel="noopener noreferrer"
            className="focus-ring mt-4 inline-flex items-center gap-2 rounded-lg bg-white px-3.5 py-2 text-sm font-medium text-slate-700 shadow-sm ring-1 ring-inset ring-slate-300 hover:bg-slate-50"
          >
            Open Claude <ExternalLink className="size-3.5" />
          </a>
          <p className="mt-4 text-xs text-slate-500">
            Job descriptions are marked as untrusted text in the batch, so instructions hidden inside a posting are ignored.
          </p>
        </Card>
      </div>

      <Card className="mt-6" title={<span className="flex items-center gap-2.5"><StepNumber n={3} /> Import Claude's reply</span>}>
        <Field label="Paste the JSON reply" hint="Code fences (```json) are fine. Nothing is saved unless the whole reply is valid.">
          <textarea
            rows={10}
            value={reply}
            onChange={(e) => setReply(e.target.value)}
            placeholder='[{"job_id": "…", "role_fit": 80, …}]'
            className={`${inputClass} font-mono text-xs`}
          />
        </Field>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button variant="primary" disabled={!reply.trim()} loading={importing} onClick={() => void runImport()} icon={<Upload className="size-4" />}>
            Import scores
          </Button>
          <Button onClick={() => fileInput.current?.click()} icon={<FileUp className="size-4" />}>
            Load from file
          </Button>
          <input ref={fileInput} type="file" accept=".json,.txt,.md" className="hidden" onChange={(e) => void loadFile(e.target.files?.[0])} />
        </div>

        {importError && (
          <div className="mt-4">
            <ErrorBox message={importError.message} details={importError.details} />
          </div>
        )}
        {result && (
          <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-900">
            <p className="font-medium">
              Imported {result.imported} scores
              {result.skipped > 0 && ` · ${result.skipped} skipped (unknown job ids)`}
              {result.hard_blocked > 0 && ` · ${result.hard_blocked} marked ineligible by hard blockers`}
            </p>
            <Link to="/jobs" className="mt-2 inline-block font-medium text-emerald-800 underline hover:text-emerald-950">
              See your ranked jobs →
            </Link>
          </div>
        )}
      </Card>
    </>
  );
}
