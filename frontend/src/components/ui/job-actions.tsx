import clsx from "clsx";
import { Bookmark, BookmarkCheck, CheckCircle2, ExternalLink } from "lucide-react";
import { relativeDate, safeUrl } from "../../lib/format";
import type { VisitInfo } from "../../types";
import { VARIANTS } from "./button";
import { Tooltip } from "./overlay";

/**
 * The job's external posting link. Unvisited: primary "View job". Visited: muted "Visited" with a
 * check. Opens in a new tab (noopener/noreferrer) at once; onOpen records the visit alongside.
 * Visiting only means the button was clicked — never that the page loaded or that you applied.
 */
export function PostingButton({ href, visit, onOpen, size = "sm", className }: {
  href: string | null | undefined;
  visit: VisitInfo;
  onOpen: () => void;
  size?: "sm" | "md";
  className?: string;
}) {
  const url = safeUrl(href);
  if (!url) return null;
  const open = (e: { stopPropagation: () => void }) => {
    e.stopPropagation();          // don't also open the job card
    onOpen();
  };
  const title = visit.visited
    ? `You opened this posting ${visit.visit_count === 1 ? "once" : `${visit.visit_count} times`}` +
      (visit.last_visited_at ? `, last ${relativeDate(visit.last_visited_at)}` : "") +
      ". Opening it is not the same as applying."
    : "Open the original job posting in a new tab";
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      title={title}
      onClick={open}
      onAuxClick={(e) => { if (e.button === 1) open(e); }}
      onKeyDown={(e) => e.stopPropagation()}
      className={clsx(
        "focus-ring inline-flex shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-control font-medium",
        "transition-[background-color,border-color,color,transform] duration-200 active:scale-[0.98]",
        size === "sm" ? "h-8 px-3 text-[13px]" : "h-9 px-3.5 text-sm",
        visit.visited
          ? "border border-border bg-subtle text-visited hover:border-border-strong hover:text-fg"
          : VARIANTS.primary,
        className,
      )}
    >
      {visit.visited ? <CheckCircle2 className="size-3.5" aria-hidden /> : null}
      {visit.visited ? "Visited" : "View job"}
      <ExternalLink className="size-3.5 opacity-70" aria-hidden />
    </a>
  );
}

/** Bookmark toggle. A separate bookmark: saving never changes the job's status or application. */
export function SaveToggle({ saved, onToggle, size = "sm", withLabel = false }: {
  saved: boolean;
  onToggle: () => void;
  size?: "sm" | "md";
  withLabel?: boolean;
}) {
  const label = saved ? "Saved — click to remove" : "Save job";
  const Icon = saved ? BookmarkCheck : Bookmark;
  return (
    <Tooltip content={label} disabled={withLabel}>
      <button
        type="button"
        aria-pressed={saved}
        aria-label={withLabel ? undefined : label}
        onClick={(e) => { e.stopPropagation(); onToggle(); }}
        onKeyDown={(e) => e.stopPropagation()}
        className={clsx(
          "focus-ring inline-flex shrink-0 items-center justify-center gap-1.5 rounded-control border font-medium",
          "transition-[background-color,border-color,color,transform] duration-150 active:scale-95",
          size === "sm" ? "h-8 text-[13px]" : "h-9 text-sm",
          withLabel ? "px-3" : size === "sm" ? "w-8" : "w-9",
          saved
            ? "border-saved/30 bg-warning-soft text-saved"
            : "border-border bg-surface text-fg-subtle hover:border-border-strong hover:text-fg",
        )}
      >
        <Icon className={clsx("size-4", saved && "fill-current/15")} aria-hidden />
        {withLabel && (saved ? "Saved" : "Save")}
      </button>
    </Tooltip>
  );
}

/** Initials tile used instead of logos (none are fetched; nothing is invented). */
export function CompanyMark({ name, size = "md" }: { name: string; size?: "sm" | "md" | "lg" }) {
  const initials = name
    .replace(/\(.*?\)/g, "")
    .split(/\s+/)
    .filter((w) => /[A-Za-z0-9]/.test(w))
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("") || "?";
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  const hues = [250, 200, 160, 30, 330, 280, 190, 15];
  const hue = hues[hash % hues.length];
  return (
    <span
      aria-hidden
      className={clsx(
        "inline-flex shrink-0 items-center justify-center rounded-lg font-semibold",
        size === "sm" ? "size-8 text-[11px]" : size === "lg" ? "size-12 text-base" : "size-10 text-[13px]",
      )}
      style={{
        background: `color-mix(in oklch, oklch(0.65 0.12 ${hue}) 16%, var(--surface))`,
        color: `color-mix(in oklch, oklch(0.55 0.14 ${hue}) 85%, var(--fg))`,
      }}
    >
      {initials}
    </span>
  );
}
