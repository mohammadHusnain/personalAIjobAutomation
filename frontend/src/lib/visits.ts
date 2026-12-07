import { useCallback } from "react";
import { api, errorMessage } from "../api";
import { patchCachedJobs, useApp } from "../context";
import type { VisitInfo } from "../types";

export const NOT_VISITED: VisitInfo = { visited: false, visit_count: 0, first_visited_at: "", last_visited_at: "" };

export interface SaveInfo {
  saved: boolean;
  saved_at: string;
}

export type JobPatch = Partial<VisitInfo & SaveInfo>;

/**
 * Optimistic job actions shared by every list and the detail page:
 *  1. update the UI at once, 2. send the request, 3. replace with what the server saved,
 *  4. on failure roll back and say so (never a false "saved").
 * Opening a posting is recorded as a visit only — never as an application.
 */
export function useJobActions(apply: (jobId: string, patch: JobPatch) => void) {
  const { notify } = useApp();

  const recordVisit = useCallback(
    async (jobId: string, previous: VisitInfo) => {
      const now = new Date().toISOString();
      apply(jobId, {
        visited: true,
        visit_count: previous.visit_count + 1,
        first_visited_at: previous.first_visited_at || now,
        last_visited_at: now,
      });
      try {
        const res = await api.postKeepalive<{ visit: VisitInfo }>(`/jobs/${encodeURIComponent(jobId)}/visit`);
        apply(jobId, res.visit);
        patchCachedJobs(jobId, { ...res.visit });
      } catch (err) {
        apply(jobId, previous);
        notify(`Couldn't save that visit, so it isn't marked as visited. ${errorMessage(err)}`, "error");
      }
    },
    [apply, notify],
  );

  const toggleSave = useCallback(
    async (jobId: string, previous: SaveInfo) => {
      const next = !previous.saved;
      apply(jobId, { saved: next, saved_at: next ? new Date().toISOString() : "" });
      try {
        const path = `/jobs/${encodeURIComponent(jobId)}/save`;
        const res = next ? await api.post<SaveInfo>(path) : await api.del<SaveInfo>(path);
        apply(jobId, { saved: res.saved, saved_at: res.saved_at });
        patchCachedJobs(jobId, { saved: res.saved, saved_at: res.saved_at });
        notify(next ? "Saved — find it under Saved jobs" : "Removed from saved jobs", "info");
      } catch (err) {
        apply(jobId, previous);
        notify(`Couldn't ${next ? "save" : "unsave"} the job; nothing changed. ${errorMessage(err)}`, "error");
      }
    },
    [apply, notify],
  );

  return { recordVisit, toggleSave };
}

/** Patch one job in a list; returns the change in visited / saved totals for counters. */
export function patchJob<T extends { job_id: string } & VisitInfo & SaveInfo>(
  items: T[], jobId: string, patch: JobPatch,
): { items: T[]; visitedDelta: number; savedDelta: number } {
  let visitedDelta = 0;
  let savedDelta = 0;
  const next = items.map((i) => {
    if (i.job_id !== jobId) return i;
    const merged = { ...i, ...patch };
    visitedDelta = Number(merged.visited) - Number(i.visited);
    savedDelta = Number(merged.saved) - Number(i.saved);
    return merged;
  });
  return { items: next, visitedDelta, savedDelta };
}
