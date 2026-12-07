import { useCallback } from "react";
import { api, errorMessage } from "../api";
import { useApp } from "../context";
import type { VisitInfo } from "../types";

export const NOT_VISITED: VisitInfo = { visited: false, visit_count: 0, first_visited_at: "", last_visited_at: "" };

/**
 * Records that the user opened a job's posting. The new tab is opened by the link itself, so
 * navigation is never delayed. The page's data is updated at once, then replaced with what the
 * server saved; if saving fails it is reverted and an error is shown (never a false "saved").
 * A visit only means the button was clicked, not that the page loaded or was read.
 */
export function useRecordVisit(apply: (jobId: string, visit: VisitInfo) => void) {
  const { notify } = useApp();
  return useCallback(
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
      } catch (err) {
        apply(jobId, previous);
        notify(`Couldn't save that visit, so it isn't marked as visited. ${errorMessage(err)}`, "error");
      }
    },
    [apply, notify],
  );
}

/** Patch one job's visit fields in a list, keeping the "visited" total in step. */
export function patchVisit<T extends { job_id: string } & VisitInfo>(
  items: T[], jobId: string, visit: VisitInfo,
): { items: T[]; delta: number } {
  let delta = 0;
  const next = items.map((i) => {
    if (i.job_id !== jobId) return i;
    delta = Number(visit.visited) - Number(i.visited);
    return { ...i, ...visit };
  });
  return { items: next, delta };
}
