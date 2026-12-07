import clsx from "clsx";
import { ClipboardCopy, Save } from "lucide-react";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, errorMessage } from "../api";
import { Button, Card, ErrorBox, PageHeader, Spinner } from "../components/ui";
import { useApi, useApp } from "../context";

export default function Reports() {
  const { notify } = useApp();
  const [kind, setKind] = useState<"daily" | "weekly">("daily");
  const { data, error, loading } = useApi<{ markdown: string }>(`/reports/${kind}`);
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

  return (
    <>
      <PageHeader
        title="Reports"
        subtitle="Your daily digest and weekly funnel, generated from the local database."
        actions={
          <>
            <Button disabled={!data} onClick={() => data && void navigator.clipboard.writeText(data.markdown).then(() => notify("Report copied as Markdown"))} icon={<ClipboardCopy className="size-4" />}>
              Copy
            </Button>
            <Button variant="primary" loading={saving} onClick={() => void save()} icon={<Save className="size-4" />}>
              Save to file
            </Button>
          </>
        }
      />
      <div className="mb-4 inline-flex rounded-lg bg-slate-100 p-1">
        {(["daily", "weekly"] as const).map((k) => (
          <button
            key={k}
            onClick={() => setKind(k)}
            className={clsx("focus-ring rounded-md px-4 py-1.5 text-sm font-medium capitalize", kind === k ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800")}
          >
            {k}
          </button>
        ))}
      </div>
      <Card>
        {error && <ErrorBox message={error} />}
        {loading && !data ? (
          <Spinner />
        ) : data ? (
          <article className="prose prose-slate prose-sm max-w-none prose-headings:font-semibold prose-h1:text-xl prose-h2:mt-6 prose-h2:text-base prose-table:text-sm prose-th:bg-slate-50 prose-th:px-3 prose-td:px-3">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{data.markdown}</ReactMarkdown>
          </article>
        ) : null}
      </Card>
    </>
  );
}
