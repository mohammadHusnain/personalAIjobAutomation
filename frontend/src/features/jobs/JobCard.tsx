import clsx from "clsx";
import { AlertTriangle, Clock, MapPin, Sparkles } from "lucide-react";
import { memo } from "react";
import { Link } from "react-router-dom";
import {
  Badge, CompanyMark, EligibilityBadge, PostingButton, SaveToggle, ScoreRing, StatusBadge, Tooltip,
} from "../../components/ui";
import {
  LOCATION_CLASS_LABELS, ROLE_FAMILY_LABELS, formatDate, relativeDate, relativeTime, workModeLabel,
} from "../../lib/format";
import { prefetchApi } from "../../context";
import { Pages } from "../../lib/pages";
import type { JobListItem } from "../../types";

/** Opening a job is the most likely next step: fetch its page code and data on hover / focus. */
function prefetchJob(jobId: string) {
  void Pages.JobDetail.preload().catch(() => undefined);
  prefetchApi(`/jobs/${jobId}`);
}

const LOCATION_TONE: Record<string, "success" | "accent" | "info"> = {
  lahore_onsite: "success",
  lahore_hybrid: "accent",
  remote_pk: "info",
};

/**
 * One job. The title is the card's link (stretched over the card), and Save / View job are
 * separate actions on top of it, so each control does exactly one thing.
 */
export const JobCard = memo(function JobCard({ job, sourceLabel, onVisit, onToggleSave, showVisitDetails = false, showEligibility = false }: {
  job: JobListItem;
  sourceLabel: string;
  onVisit: (job: JobListItem) => void;
  onToggleSave: (job: JobListItem) => void;
  showVisitDetails?: boolean;
  showEligibility?: boolean;
}) {
  const href = job.official_job_url || job.application_url;
  const posted = job.posted_at ? `Posted ${relativeDate(job.posted_at)}` : "Post date unknown";
  return (
    <li
      onMouseEnter={() => prefetchJob(job.job_id)}
      onFocus={() => prefetchJob(job.job_id)}
      className={clsx(
        "group relative rounded-card border bg-surface shadow-card",
        "transition-[border-color,box-shadow,transform,background-color] duration-150 ease-out",
        "hover:-translate-y-px hover:border-border-strong hover:shadow-raised",
        "focus-within:border-border-strong",
        job.visited ? "border-border" : "border-border",
      )}
    >
      <div className="flex gap-3.5 p-4 sm:items-center sm:gap-4 sm:px-5">
        <CompanyMark name={job.company} />

        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-2">
            <Link
              to={`/jobs/${job.job_id}`}
              className="focus-ring min-w-0 rounded-sm text-[15px] font-semibold leading-snug text-fg after:absolute after:inset-0 after:rounded-card after:content-[''] hover:text-accent"
            >
              <span className="line-clamp-2">{job.title}</span>
            </Link>
            {job.blockers.length > 0 && job.status !== "Unverified" && (
              <Tooltip content={job.blockers.join(" · ")}>
                <span className="relative z-10 mt-0.5 shrink-0 text-danger" tabIndex={0} aria-label={`Hard blockers: ${job.blockers.join("; ")}`}>
                  <AlertTriangle className="size-4" aria-hidden />
                </span>
              </Tooltip>
            )}
          </div>

          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[13px] text-fg-muted">
            <span className="font-medium text-fg">{job.company}</span>
            <span className="inline-flex items-center gap-1">
              <MapPin className="size-3.5 text-fg-subtle" aria-hidden /> {job.location || "Location unknown"}
            </span>
            {job.work_mode && <span>· {workModeLabel(job.work_mode)}</span>}
            {job.experience_range && <span>· {job.experience_range}</span>}
          </p>

          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            {job.is_new && <Badge tone="warning" icon={Sparkles} title="First found in the last 24 hours">Just found</Badge>}
            {job.role_family && <Badge>{ROLE_FAMILY_LABELS[job.role_family] ?? job.role_family}</Badge>}
            {job.location_class && (
              <Badge tone={LOCATION_TONE[job.location_class] ?? "neutral"}>
                {LOCATION_CLASS_LABELS[job.location_class] ?? job.location_class}
              </Badge>
            )}
            {(showEligibility || job.status === "Unverified") && <EligibilityBadge status={job.status} blockers={job.blockers} />}
            {!["New", "Unverified"].includes(job.status) && <StatusBadge status={job.status} />}
            <span className="inline-flex items-center gap-1 text-xs text-fg-subtle sm:hidden">
              <Clock className="size-3" aria-hidden /> {posted.replace("Posted ", "")} · {sourceLabel}
            </span>
          </div>

          {showVisitDetails && job.visited && (
            <p className="mt-2 text-xs text-fg-subtle">
              First opened {formatDate(job.first_visited_at)} · last {relativeTime(job.last_visited_at)} ·{" "}
              {job.visit_count === 1 ? "once" : `${job.visit_count} times`}
            </p>
          )}
        </div>

        <div className="hidden w-32 shrink-0 text-right text-xs text-fg-subtle md:block">
          <p title={job.posted_precision === "date" ? "The source gives only a date (counted from 00:00)" : undefined}>
            {posted}
            {job.posted_precision === "date" && <span className="ml-1 rounded bg-subtle px-1 text-[10px]">date</span>}
          </p>
          <p className="mt-0.5 truncate">via {sourceLabel}</p>
        </div>

        <div className="hidden shrink-0 sm:block">
          <ScoreRing score={job.score} preScore={job.pre_score} />
        </div>

        <div className="relative z-10 hidden shrink-0 items-center gap-2 sm:flex">
          <SaveToggle saved={job.saved} onToggle={() => onToggleSave(job)} />
          <PostingButton href={href} visit={job} onOpen={() => onVisit(job)} className="w-[6.5rem]" />
        </div>
      </div>

      {/* Phone: score + actions in their own row with full-size touch targets. */}
      <div className="relative z-10 flex items-center gap-2 border-t border-border px-4 py-2.5 sm:hidden">
        <ScoreRing score={job.score} preScore={job.pre_score} size="sm" />
        <span className="flex-1" />
        <SaveToggle saved={job.saved} onToggle={() => onToggleSave(job)} size="md" />
        <PostingButton href={href} visit={job} onOpen={() => onVisit(job)} size="md" />
      </div>
    </li>
  );
});
