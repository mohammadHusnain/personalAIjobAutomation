import { ClipboardCopy, FileText, Save } from "lucide-react";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, errorMessage } from "../api";
import { Button, Card, EmptyState, ErrorState, PageHeader, Segmented, Skeleton } from "../components/ui";
import { useApi, useApp } from "../context";

export default function Reports() {
  const { notify } = useApp();
  const [kind, setKind] = useState<"daily" | "weekly">("daily");
  const { data, error, loading, reload } = useApi<{ markdown: string }>(`/reports/${kind}`);
  const [saving, setSaving] = useState(false);

  async function save() {
    setSaving(true);
    try {
      const { path } = await api.post<{ path: string }>(`/reports/${kind}/save`);
      notify(`Saved to ${path}`);
    } catch (err) {
      notify(errorMessage(err), "error");
    } finally {
      setSaving(false);
    }
  }

  async function copy() {
    if (!data) return;
    try {
      await navigator.clipboard.writeText(data.markdown);
      notify("Report copied as Markdown");
    } catch {
      notify("Couldn't copy to the clipboard", "error");
    }
  }

  return (
    <>
      <PageHeader
        title="Reports"
        subtitle="Your daily digest and weekly funnel, generated from the local database."
        actions={
          <>
            <Button disabled={!data} onClick={() => void copy()} icon={<ClipboardCopy className="size-4" aria-hidden />}>Copy</Button>
            <Button variant="primary" loading={saving} onClick={() => void save()} icon={<Save className="size-4" aria-hidden />}>Save to file</Button>
          </>
        }
      />
      <div className="mb-4">
        <Segmented label="Report" value={kind} onChange={setKind} options={[{ value: "daily", label: "Daily" }, { value: "weekly", label: "Weekly" }]} />
      </div>
      <Card>
        {error && !data ? (
          <ErrorState message={error} onRetry={reload} />
        ) : loading && !data ? (
          <div className="space-y-3">
            <Skeleton className="h-6 w-48" />
            {[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-4" />)}
          </div>
        ) : data?.markdown ? (
          <article className={`prose prose-sm max-w-none transition-opacity dark:prose-invert prose-headings:font-semibold prose-h1:text-xl prose-h2:mt-6 prose-h2:text-base prose-a:text-accent prose-table:text-sm prose-th:px-3 prose-td:px-3 ${loading ? "opacity-60" : ""}`}>
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{data.markdown}</ReactMarkdown>
          </article>
        ) : (
          <EmptyState icon={<FileText />} title="Nothing to report yet" />
        )}
      </Card>
    </>
  );
}
