import clsx from "clsx";
import { ExternalLink, Radar } from "lucide-react";
import { Button, Card, ErrorBox, PageHeader, Spinner } from "../components/ui";
import { useApi, useApp } from "../context";
import { formatDateTime } from "../lib/format";
import type { SourcesResponse } from "../types";

const HEALTH: Record<string, string> = {
  ok: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  degraded: "bg-amber-50 text-amber-800 ring-amber-200",
  empty: "bg-slate-100 text-slate-600 ring-slate-200",
  failed: "bg-rose-50 text-rose-700 ring-rose-200",
  "browse-only": "bg-sky-50 text-sky-700 ring-sky-200",
  "not configured": "bg-zinc-100 text-zinc-600 ring-zinc-200",
};

const MANUAL_LABELS: Record<string, string> = {
  rozee: "Rozee.pk",
  linkedin: "LinkedIn",
  indeed: "Indeed Pakistan",
};

function querySuffix(url: string): string {
  try {
    const u = new URL(url);
    const q = u.searchParams.get("keywords") ?? u.searchParams.get("q");
    return q ?? decodeURIComponent(u.pathname.split("/").pop() ?? url);
  } catch {
    return url;
  }
}

export default function Sources() {
  const { runningTask, startTask, tasks } = useApp();
  const { data, error, loading } = useApi<SourcesResponse>("/sources");
  const testing = runningTask === "sources_test";
  const lastResults = (tasks.sources_test?.result?.results as { name: string; health: string; listings: number; detail: string }[] | undefined) ?? [];
  const detailFor = Object.fromEntries(lastResults.map((r) => [r.name, r]));

  if (loading && !data) return <Spinner />;
  if (error) return <ErrorBox message={error} />;
  if (!data) return null;

  return (
    <>
      <PageHeader
        title="Sources"
        subtitle="Where jobs come from. Automatic sources are refreshed every 2 hours and respect each site's robots.txt and rate limits. LinkedIn and Indeed: use “Add job from link” on the Jobs page."
        actions={
          <Button variant="primary" loading={testing} disabled={runningTask !== null && !testing} onClick={() => void startTask("/sources/test")} icon={<Radar className="size-4" />}>
            {testing ? "Testing…" : "Test all sources"}
          </Button>
        }
      />

      <Card padded={false}>
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs font-medium uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-2.5">Source</th>
                <th className="px-5 py-2.5">Access</th>
                <th className="px-5 py-2.5">Health</th>
                <th className="px-5 py-2.5">Last refresh</th>
                <th className="px-5 py-2.5">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.items.map((s) => {
                const res = detailFor[s.name];
                const health = s.enabled ? (res?.health ?? s.health) : "disabled";
                return (
                  <tr key={s.name} className={clsx(!s.enabled && "opacity-60")}>
                    <td className="px-5 py-3">
                      <p className="font-medium text-slate-900">{s.display_name}</p>
                      <p className="text-xs text-slate-400">{s.source_type.replace(/_/g, " ")}</p>
                    </td>
                    <td className="px-5 py-3 text-slate-600">{s.access_method.replace(/_/g, " ")}</td>
                    <td className="px-5 py-3">
                      <span className={clsx("inline-flex rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", HEALTH[health] ?? "bg-slate-100 text-slate-600 ring-slate-200")}>
                        {health}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-5 py-3 text-xs text-slate-500">
                      {s.last_success_at ? <p className="text-emerald-700">OK {formatDateTime(s.last_success_at)}</p> : null}
                      {s.last_error && s.last_attempt_at !== s.last_success_at ? (
                        <p className="text-rose-700">Failed {formatDateTime(s.last_attempt_at)}</p>
                      ) : null}
                      {!s.last_attempt_at && (s.last_tested ? `tested ${formatDateTime(s.last_tested)}` : "never")}
                    </td>
                    <td className="max-w-md px-5 py-3 text-xs text-slate-500">
                      {res
                        ? `${res.listings} jobs${res.detail ? ` · ${res.detail}` : ""}`
                        : !s.enabled
                          ? "Disabled in config/sources.yaml"
                          : s.last_error && s.last_attempt_at !== s.last_success_at
                            ? <span className="text-rose-700">{s.last_error}</span>
                            : ""}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card title="Search manually">
          <p className="mb-4 text-sm text-slate-600">
            These sites can't (or mustn't) be read automatically. Open a search, then add jobs you like to your shortlist.
          </p>
          <div className="space-y-4">
            {Object.entries(data.manual_links).map(([site, links]) => (
              <div key={site}>
                <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-slate-400">{MANUAL_LABELS[site] ?? site}</p>
                <div className="flex flex-wrap gap-2">
                  {links.map((url) => (
                    <a key={url} href={url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-indigo-50 hover:text-indigo-700">
                      {querySuffix(url)} <ExternalLink className="size-3" />
                    </a>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card title="Company job boards">
          <p className="mb-3 text-sm text-slate-600">
            Boards are read automatically when they use Greenhouse, Lever, Workable, Ashby or Recruitee. Edit them in <code className="rounded bg-slate-100 px-1 text-xs">config/sources.yaml</code>.
          </p>
          <ul className="divide-y divide-slate-100 text-sm">
            {data.company_boards.map((b) => (
              <li key={b.name} className="flex items-center justify-between gap-3 py-2">
                <span className="font-medium text-slate-800">{b.name}</span>
                {b.careers_url ? (
                  <span className="truncate text-xs text-emerald-700">{b.ats_type || "linked"} · {b.careers_url.replace(/^https?:\/\//, "")}</span>
                ) : (
                  <span className="text-xs text-amber-700">no board link — checked manually</span>
                )}
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}
