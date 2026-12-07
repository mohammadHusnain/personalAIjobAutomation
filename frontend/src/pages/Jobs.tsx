import { Briefcase, CircleHelp, Link2 } from "lucide-react";
import { useState } from "react";
import { Button, EmptyState, PageHeader, Segmented } from "../components/ui";
import { AddJobDialog } from "../features/jobs/AddJobDialog";
import { JobBrowser } from "../features/jobs/JobBrowser";
import { useRefresh } from "../features/refresh/refresh";
import { BASE_DEFAULTS, type JobFilterControls } from "../hooks/useJobFilters";
import { relativeTime } from "../lib/format";

export default function Jobs() {
  const [adding, setAdding] = useState(false);
  const { status } = useRefresh();
  return (
    <>
      <JobBrowser
        defaults={BASE_DEFAULTS}
        storageKey="jobsearch.discover.filters"
        header={(data, loading) => (
          <PageHeader
            title="Discover jobs"
            subtitle="Frontend, backend, full-stack and product engineering roles asking for at most 2 years, in Lahore or remote-from-Pakistan."
            meta={
              <>
                <span><b className="font-semibold text-fg">{loading && !data ? "…" : data?.total ?? 0}</b> matching</span>
                <span>· {data?.new_count ?? 0} found in the last 24h</span>
                <span>· {data?.visited_count ?? 0} visited</span>
                <span>· {data?.saved_count ?? 0} saved</span>
                {status?.last_success_at && <span>· updated {relativeTime(status.last_success_at)}</span>}
              </>
            }
            actions={
              <Button onClick={() => setAdding(true)} icon={<Link2 className="size-4" aria-hidden />}>
                Add job from link
              </Button>
            }
          />
        )}
        empty={(filtered, reset, filters) =>
          filters.status === "Unverified" ? (
            <EmptyState icon={<CircleHelp />} title="Nothing needs a manual check">
              Jobs whose location, experience, duties or posting date couldn't be confirmed show up here.
            </EmptyState>
          ) : (
            <EmptyState
              icon={<Briefcase />}
              title={filtered ? "No jobs match these filters" : "No new matching jobs in the last 24 hours"}
              action={filtered ? <Button onClick={reset}>Clear filters</Button> : undefined}
            >
              {filtered
                ? "Try removing a filter or choosing a longer posting period."
                : "Few sources post daily. Try “Last 7 days” under Posted, or refresh jobs from the header."}
            </EmptyState>
          )
        }
        beforeList={(controls: JobFilterControls) => <ViewSwitch controls={controls} />}
      />
      <AddJobDialog open={adding} onClose={() => setAdding(false)} />
    </>
  );
}

function ViewSwitch({ controls }: { controls: JobFilterControls }) {
  const needsCheck = controls.filters.status === "Unverified";
  return (
    <div className="mb-4 flex flex-wrap items-center gap-3">
      <Segmented
        label="Which jobs"
        value={needsCheck ? "check" : "eligible"}
        onChange={(v) => controls.set("status", v === "check" ? "Unverified" : "")}
        options={[{ value: "eligible", label: "Eligible" }, { value: "check", label: "Needs check" }]}
      />
      {needsCheck && (
        <p className="text-xs text-fg-subtle">
          Couldn't confirm location, experience, duties or posting date. No date window applies here.
        </p>
      )}
    </div>
  );
}
