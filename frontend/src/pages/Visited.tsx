import { Eye } from "lucide-react";
import { ButtonLink, EmptyState, PageHeader } from "../components/ui";
import { JobBrowser } from "../features/jobs/JobBrowser";
import { BASE_DEFAULTS, type JobFilters } from "../hooks/useJobFilters";

const DEFAULTS: JobFilters = { ...BASE_DEFAULTS, within: 30, sort: "visited" };
const LOCKED: Partial<JobFilters> = { visited: "yes" };

export default function Visited() {
  return (
    <JobBrowser
      defaults={DEFAULTS}
      locked={LOCKED}
      storageKey="jobsearch.visited.filters"
      showVisitDetails
      header={(data) => (
        <PageHeader
          title="Visited jobs"
          subtitle="Postings you have opened with “View job”, most recent first. Opening a posting is not applying: application status is tracked separately."
          meta={
            <>
              <span><b className="font-semibold text-fg">{data?.total ?? 0}</b> visited</span>
              <span>· {data?.saved_count ?? 0} of them saved</span>
              <span>· postings from the last 30 days</span>
            </>
          }
        />
      )}
      empty={(filtered, reset) => (
        <EmptyState
          icon={<Eye />}
          title={filtered ? "No visited jobs match these filters" : "You haven't opened any postings yet"}
          action={filtered
            ? <button className="text-sm font-medium text-accent hover:underline" onClick={reset}>Clear filters</button>
            : <ButtonLink to="/jobs" variant="primary">Discover jobs</ButtonLink>}
        >
          {filtered ? "Try removing a filter." : "Jobs appear here after you click “View job”."}
        </EmptyState>
      )}
    />
  );
}
