import clsx from "clsx";
import { Briefcase } from "lucide-react";
import { useCallback, type ReactNode } from "react";
import { EmptyState, ErrorState, JobRowSkeleton, Pagination } from "../../components/ui";
import { useApi } from "../../context";
import { apiQuery, useJobFilters, type JobFilterControls, type JobFilters } from "../../hooks/useJobFilters";
import { patchJob, useJobActions, type JobPatch } from "../../lib/visits";
import type { JobListItem, JobsResponse } from "../../types";
import { FilterBar } from "./FilterBar";
import { JobCard } from "./JobCard";

export const PAGE_SIZE = 25;

/**
 * The job list used by Discover, Saved and Visited: filters (URL-backed), server paging,
 * skeleton / empty / error states and optimistic Save + View job. `locked` filters are fixed by
 * the page (e.g. saved=yes) and are not shown as removable.
 */
export function JobBrowser({ defaults, locked = {}, storageKey, showVisitDetails = false, showEligibility = false, header, empty, beforeList }: {
  defaults: JobFilters;
  locked?: Partial<JobFilters>;
  storageKey: string;
  showVisitDetails?: boolean;
  showEligibility?: boolean;
  header: (data: JobsResponse | null, loading: boolean) => ReactNode;
  empty: (filtered: boolean, reset: () => void, filters: JobFilters) => ReactNode;
  beforeList?: (controls: JobFilterControls) => ReactNode;
}) {
  const controls = useJobFilters({ defaults, storageKey });
  const { filters, set, reset, restoring } = controls;
  const { data, setData, error, loading, reload } = useApi<JobsResponse>(
    restoring ? null : apiQuery(filters, PAGE_SIZE, locked));

  const apply = useCallback((jobId: string, patch: JobPatch) => {
    setData((d) => {
      if (!d) return d;
      const { items, visitedDelta, savedDelta } = patchJob(d.items, jobId, patch);
      return { ...d, items, visited_count: d.visited_count + visitedDelta, saved_count: d.saved_count + savedDelta };
    });
  }, [setData]);
  const { recordVisit, toggleSave } = useJobActions(apply);
  const onVisit = useCallback((j: JobListItem) => void recordVisit(j.job_id, j), [recordVisit]);
  const onToggleSave = useCallback((j: JobListItem) => void toggleSave(j.job_id, j), [toggleSave]);

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const labels = data?.source_labels ?? {};
  const filtered = JSON.stringify({ ...filters, page: 1 }) !== JSON.stringify({ ...defaults, page: 1 });

  return (
    <>
      {header(data, loading)}
      {beforeList?.(controls)}
      <FilterBar
        controls={controls}
        defaults={defaults}
        locked={locked}
        sources={data?.sources ?? []}
        sourceLabels={labels}
        statuses={data?.statuses ?? []}
        bands={data?.bands ?? []}
      />

      <section aria-label="Results" className="mt-4">
        <p className="sr-only" aria-live="polite">{loading ? "Loading jobs" : `${total} jobs found`}</p>
        {error && <div className="mb-3"><ErrorState message={error} onRetry={reload} /></div>}
        {!data && (loading || restoring) ? (
          <div className="rounded-card border border-border bg-surface"><JobRowSkeleton /></div>
        ) : items.length === 0 && !error ? (
          <div className="rounded-card border border-dashed border-border-strong bg-surface">
            {empty(filtered, reset, filters) ?? (
              <EmptyState icon={<Briefcase />} title="No jobs here yet" />
            )}
          </div>
        ) : (
          <div aria-busy={loading} className={clsx("transition-opacity duration-150", loading && "opacity-60")}>
            <ul className="space-y-2.5">
              {items.map((j) => (
                <JobCard
                  key={j.job_id}
                  job={j}
                  sourceLabel={labels[j.source] ?? j.source}
                  onVisit={onVisit}
                  onToggleSave={onToggleSave}
                  showVisitDetails={showVisitDetails}
                  showEligibility={showEligibility}
                />
              ))}
            </ul>
            {pages > 1 && (
              <div className="mt-4 rounded-card border border-border bg-surface">
                <Pagination
                  page={filters.page}
                  pages={pages}
                  total={total}
                  pageSize={PAGE_SIZE}
                  onChange={(p) => {
                    set("page", p);
                    window.scrollTo({ top: 0, behavior: "smooth" });
                  }}
                />
              </div>
            )}
          </div>
        )}
      </section>
    </>
  );
}
