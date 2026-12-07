import clsx from "clsx";
import {
  AlertTriangle, BadgeCheck, CircleDashed, CircleHelp, type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";

export type Tone = "neutral" | "accent" | "success" | "warning" | "danger" | "info" | "saved";

const TONES: Record<Tone, string> = {
  neutral: "bg-subtle text-fg-muted ring-border",
  accent: "bg-accent-soft text-accent ring-accent/20",
  success: "bg-success-soft text-success ring-success/20",
  warning: "bg-warning-soft text-warning ring-warning/25",
  danger: "bg-danger-soft text-danger ring-danger/20",
  info: "bg-info-soft text-info ring-info/20",
  saved: "bg-warning-soft text-saved ring-saved/25",
};

export function Badge({ tone = "neutral", icon: Icon, children, className, title }: {
  tone?: Tone;
  icon?: LucideIcon;
  children: ReactNode;
  className?: string;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={clsx(
        "inline-flex h-5 shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-2 text-[11px] font-medium ring-1 ring-inset",
        TONES[tone],
        className,
      )}
    >
      {Icon && <Icon className="size-3" aria-hidden />}
      {children}
    </span>
  );
}

/** Application-lifecycle status. Tone groups: open, in progress, done-good, done-bad. */
const STATUS_TONE: Record<string, Tone> = {
  New: "neutral",
  Shortlisted: "info",
  Preparing: "warning",
  Approved: "accent",
  "Submission unconfirmed": "warning",
  Applied: "success",
  "Follow-up Due": "warning",
  Interview: "info",
  Offer: "success",
  Rejected: "danger",
  Ineligible: "danger",
  Unverified: "warning",
  Withdrawn: "neutral",
  Closed: "neutral",
  Duplicate: "neutral",
};

export function StatusBadge({ status }: { status: string }) {
  return <Badge tone={STATUS_TONE[status] ?? "neutral"}>{status}</Badge>;
}

const BAND_TONE: Record<string, Tone> = {
  "High priority": "success",
  "Worth reviewing": "warning",
  "Low priority": "neutral",
  "Do not prioritize": "danger",
};

export function BandBadge({ band }: { band: string | null }) {
  if (!band) return null;
  return <Badge tone={BAND_TONE[band] ?? "neutral"}>{band}</Badge>;
}

/**
 * Eligibility is decided by the backend rules (role, 0-2 years, location, date) and is shown
 * apart from the AI match score: a high score never makes a job eligible.
 */
export function EligibilityBadge({ status, blockers = [] }: { status: string; blockers?: string[] }) {
  if (status === "Ineligible") {
    return <Badge tone="danger" icon={AlertTriangle} title={blockers.join("\n") || undefined}>Ineligible</Badge>;
  }
  if (status === "Unverified") {
    return <Badge tone="warning" icon={CircleHelp} title="Location, experience, duties or posting date could not be confirmed">Needs check</Badge>;
  }
  if (blockers.length > 0) {
    return <Badge tone="danger" icon={AlertTriangle} title={blockers.join("\n")}>Blocker</Badge>;
  }
  return <Badge tone="success" icon={BadgeCheck} title="Passes the role, experience, location and date rules">Eligible</Badge>;
}

export function NotScoredBadge() {
  return <Badge icon={CircleDashed}>Not scored</Badge>;
}
