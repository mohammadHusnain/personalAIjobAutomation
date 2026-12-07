import { Bookmark } from "lucide-react";
import { ButtonLink, EmptyState, PageHeader } from "../components/ui";
import { JobBrowser } from "../features/jobs/JobBrowser";
import { BASE_DEFAULTS, type JobFilters } from "../hooks/useJobFilters";

const DEFAULTS: JobFilters = { ...BASE_DEFAULTS, within: 30, sort: "saved" };
const LOCKED: Partial<JobFilters> = { saved: "yes" };

export default function Saved() {
  return (
    <JobBrowser
      defaults={DEFAULTS}
      locked={LOCKED}
      storageKey="jobsearch.saved.filters"
      header={(data) => (
        <PageHeader
          title="Saved jobs"
          subtitle="Your bookmarks. Saving is separate from shortlisting: it never starts an application or changes a job's status."
          meta={
            <>
              <span><b className="font-semibold text-fg">{data?.total ?? 0}</b> saved</span>
              <span>· {data?.visited_count ?? 0} of them visited</span>
              <span>· postings from the last 30 days</span>
            </>
          }
        />
      )}
      empty={(filtered, reset) => (
        <EmptyState
          icon={<Bookmark />}
          title={filtered ? "No saved jobs match these filters" : "No saved jobs yet"}
          action={filtered
            ? <button className="text-sm font-medium text-accent hover:underline" onClick={reset}>Clear filters</button>
            : <ButtonLink to="/jobs" variant="primary">Discover jobs</ButtonLink>}
        >
          {filtered ? "Try removing a filter." : "Use the bookmark button on any job to keep it here."}
        </EmptyState>
      )}
    />
  );
}
