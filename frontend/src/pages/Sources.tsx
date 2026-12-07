import { AlertTriangle, CheckCircle2, CircleDashed, ExternalLink, Globe, MinusCircle, Radar, XCircle } from "lucide-react";
import {
  Badge, Button, Card, ErrorState, JobRowSkeleton, PageHeader, type Tone,
} from "../components/ui";
import { useApi, useApp } from "../context";
import { formatDateTime } from "../lib/format";
import type { SourcesResponse } from "../types";

const HEALTH: Record<string, { tone: Tone; icon: typeof CheckCircle2 }> = {
  ok: { tone: "success", icon: CheckCircle2 },
  degraded: { tone: "warning", icon: AlertTriangle },
  empty: { tone: "neutral", icon: CircleDashed },
  failed: { tone: "danger", icon: XCircle },
  "browse-only": { tone: "info", icon: Globe },
  "not configured": { tone: "neutral", icon: MinusCircle },
  disabled: { tone: "neutral", icon: MinusCircle },
  unknown: { tone: "neutral", icon: CircleDashed },
};

const MANUAL_LABELS: Record<string, string> = { rozee: "Rozee.pk", linkedin: "LinkedIn", indeed: "Indeed Pakistan" };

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
  const { data, error, loading, reload } = useApi<SourcesResponse>("/sources");
  const testing = runningTask === "sources_test";
  const lastResults = (tasks.sources_test?.result?.results as { name: string; health: string; listings: number; detail: string }[] | undefined) ?? [];
  const detailFor = Object.fromEntries(lastResults.map((r) => [r.name, r]));

  return (
    <>
      <PageHeader
        title="Sources"
        subtitle="Where jobs come from. Automatic sources are refreshed every 2 hours and respect each site's robots.txt and rate limits. For LinkedIn and Indeed, use “Add job from link” on Discover."
        actions={
          <Button variant="primary" loading={testing} disabled={runningTask !== null && !testing} onClick={() => void startTask("/sources/test")} icon={<Radar className="size-4" aria-hidden />}>
            {testing ? "Testing…" : "Test all sources"}
          </Button>
        }
      />

      {error && !data && <ErrorState message={error} onRetry={reload} />}
      {loading && !data ? (
        <div className="rounded-card border border-border bg-surface"><JobRowSkeleton rows={5} /></div>
      ) : data && (
        <>
          <ul className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {data.items.map((s) => {
              const res = detailFor[s.name];
              const health = s.enabled ? (res?.health ?? s.health ?? "unknown") : "disabled";
              const h = HEALTH[health] ?? HEALTH.unknown;
              const failedLast = Boolean(s.last_error && s.last_attempt_at !== s.last_success_at);
              return (
                <li key={s.name} className={`rounded-card border border-border bg-surface p-4 shadow-card ${s.enabled ? "" : "opacity-70"}`}>
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-medium text-fg">{s.display_name}</p>
                      <p className="text-xs text-fg-subtle">{s.source_type.replace(/_/g, " ")} · {s.access_method.replace(/_/g, " ")}</p>
                    </div>
                    <Badge tone={h.tone} icon={h.icon}>{health}</Badge>
                  </div>
                  <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
                    <div>
                      <dt className="text-fg-subtle">Last success</dt>
                      <dd className="text-fg">{s.last_success_at ? formatDateTime(s.last_success_at) : "—"}</dd>
                    </div>
                    <div>
                      <dt className="text-fg-subtle">Last attempt</dt>
                      <dd className={failedLast ? "text-danger" : "text-fg"}>
                        {s.last_attempt_at ? `${failedLast ? "Failed " : ""}${formatDateTime(s.last_attempt_at)}` : s.last_tested ? `Tested ${formatDateTime(s.last_tested)}` : "Never"}
                      </dd>
                    </div>
                  </dl>
                  {(res || !s.enabled || failedLast) && (
                    <p className={`mt-2 text-xs ${failedLast && !res ? "text-danger" : "text-fg-muted"}`}>
                      {res
                        ? `Test: ${res.listings} jobs${res.detail ? ` · ${res.detail}` : ""}`
                        : !s.enabled
                          ? "Disabled in config/sources.yaml"
                          : s.last_error}
                    </p>
                  )}
                </li>
              );
            })}
          </ul>

          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card title="Search manually" description="Sites that can't (or mustn't) be read automatically">
              <div className="space-y-4">
                {Object.entries(data.manual_links).map(([site, links]) => (
                  <div key={site}>
                    <p className="mb-1.5 text-xs font-semibold text-fg-muted">{MANUAL_LABELS[site] ?? site}</p>
                    <div className="flex flex-wrap gap-1.5">
                      {links.map((url) => (
                        <a key={url} href={url} target="_blank" rel="noopener noreferrer"
                          className="focus-ring inline-flex h-7 items-center gap-1 rounded-full border border-border bg-surface px-3 text-xs font-medium text-fg-muted transition-colors hover:border-accent/30 hover:bg-accent-soft hover:text-accent">
                          {querySuffix(url)} <ExternalLink className="size-3" aria-hidden />
                        </a>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
              <p className="mt-4 text-xs text-fg-subtle">Found something? Add it with “Add job from link” on Discover — the same rules apply.</p>
            </Card>

            <Card title="Company job boards" description={<>Read automatically on Greenhouse, Lever, Workable, Ashby or Recruitee. Edit in <code className="rounded bg-subtle px-1">config/sources.yaml</code>.</>} padded={false}>
              <ul className="divide-y divide-border text-sm">
                {data.company_boards.map((b) => (
                  <li key={b.name} className="flex items-center justify-between gap-3 px-5 py-2.5">
                    <span className="font-medium text-fg">{b.name}</span>
                    {b.careers_url ? (
                      <span className="truncate text-xs text-fg-muted">{b.ats_type || "linked"} · {b.careers_url.replace(/^https?:\/\//, "")}</span>
                    ) : (
                      <Badge tone="warning">No board link — check manually</Badge>
                    )}
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        </>
      )}
    </>
  );
}
