import clsx from "clsx";
import { CheckCircle2, ExternalLink as ExternalIcon, Loader2 } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { relativeDate, safeUrl, scoreTone } from "../lib/format";
import type { VisitInfo } from "../types";

type Variant = "primary" | "secondary" | "ghost" | "danger" | "success";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-indigo-600 text-white hover:bg-indigo-700 shadow-sm disabled:bg-indigo-300",
  secondary:
    "bg-white text-slate-700 ring-1 ring-inset ring-slate-300 hover:bg-slate-50 shadow-sm disabled:text-slate-400",
  ghost: "text-slate-600 hover:bg-slate-100 hover:text-slate-900 disabled:text-slate-300",
  danger: "bg-white text-rose-700 ring-1 ring-inset ring-rose-200 hover:bg-rose-50 disabled:text-rose-300",
  success: "bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm disabled:bg-emerald-300",
};

export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  icon,
  className,
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: "sm" | "md";
  loading?: boolean;
  icon?: ReactNode;
}) {
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      className={clsx(
        "focus-ring inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:cursor-not-allowed",
        size === "sm" ? "px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        VARIANTS[variant],
        className,
      )}
    >
      {loading ? <Loader2 className="size-4 animate-spin" /> : icon}
      {children}
    </button>
  );
}

export function Card({ title, actions, children, className, padded = true }: {
  title?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  padded?: boolean;
}) {
  return (
    <section className={clsx("rounded-xl bg-white shadow-sm ring-1 ring-slate-200", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          {actions && <div className="flex items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={clsx(padded && "p-5")}>{children}</div>
    </section>
  );
}

const STATUS_STYLES: Record<string, string> = {
  New: "bg-slate-100 text-slate-700 ring-slate-200",
  Shortlisted: "bg-sky-50 text-sky-700 ring-sky-200",
  Preparing: "bg-amber-50 text-amber-800 ring-amber-200",
  Approved: "bg-violet-50 text-violet-700 ring-violet-200",
  Applied: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  "Follow-up Due": "bg-orange-50 text-orange-700 ring-orange-200",
  Interview: "bg-cyan-50 text-cyan-700 ring-cyan-200",
  Offer: "bg-green-100 text-green-800 ring-green-300",
  Rejected: "bg-rose-50 text-rose-700 ring-rose-200",
  Ineligible: "bg-red-50 text-red-700 ring-red-200",
  "Submission unconfirmed": "bg-yellow-50 text-yellow-800 ring-yellow-300",
};

export function StatusBadge({ status }: { status: string }) {
  return (
    <span
      className={clsx(
        "inline-flex items-center whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset",
        STATUS_STYLES[status] ?? "bg-zinc-100 text-zinc-600 ring-zinc-200",
      )}
    >
      {status}
    </span>
  );
}

const BAND_STYLES: Record<string, string> = {
  "High priority": "bg-emerald-50 text-emerald-700 ring-emerald-200",
  "Worth reviewing": "bg-amber-50 text-amber-800 ring-amber-200",
  "Low priority": "bg-slate-100 text-slate-600 ring-slate-200",
  "Do not prioritize": "bg-rose-50 text-rose-700 ring-rose-200",
};

export function BandBadge({ band }: { band: string | null }) {
  if (!band) return null;
  return (
    <span
      className={clsx(
        "inline-flex items-center whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset",
        BAND_STYLES[band] ?? "bg-slate-100 text-slate-600 ring-slate-200",
      )}
    >
      {band}
    </span>
  );
}

const SCORE_STYLES: Record<string, string> = {
  emerald: "bg-emerald-600 text-white",
  amber: "bg-amber-500 text-white",
  slate: "bg-slate-500 text-white",
  rose: "bg-rose-500 text-white",
};

const PRE_STYLES: Record<string, string> = {
  emerald: "text-emerald-700 ring-emerald-300",
  amber: "text-amber-700 ring-amber-300",
  slate: "text-slate-600 ring-slate-300",
  rose: "text-rose-600 ring-rose-300",
};

export function ScoreBadge({ score, preScore, large = false }: {
  score: number | null;
  preScore?: number;
  large?: boolean;
}) {
  const size = large ? "size-14 text-xl" : "size-10 text-sm";
  if (score !== null) {
    return (
      <span
        title="Claude-weighted fit score"
        className={clsx("inline-flex shrink-0 items-center justify-center rounded-lg font-bold tabular-nums", size, SCORE_STYLES[scoreTone(score)])}
      >
        {Math.round(score)}
      </span>
    );
  }
  const pre = preScore ?? 0;
  return (
    <span
      title="Keyword pre-score — not scored by Claude yet"
      className={clsx(
        "inline-flex shrink-0 flex-col items-center justify-center rounded-lg bg-white font-semibold tabular-nums ring-1 ring-inset ring-dashed",
        size,
        PRE_STYLES[scoreTone(pre)],
      )}
    >
      <span className="leading-none">{Math.round(pre)}</span>
      <span className="text-[9px] font-medium uppercase leading-none tracking-wide opacity-70">pre</span>
    </span>
  );
}

export function ExternalLinkButton({ href, children, variant = "secondary", size = "md" }: {
  href: string | null | undefined;
  children: ReactNode;
  variant?: Variant;
  size?: "sm" | "md";
}) {
  const url = safeUrl(href);
  if (!url) return null;
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      onClick={(e) => e.stopPropagation()}
      className={clsx(
        "focus-ring inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors",
        size === "sm" ? "px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        VARIANTS[variant],
      )}
    >
      {children}
      <ExternalIcon className="size-3.5" />
    </a>
  );
}

/**
 * The job's external posting link. Unvisited: primary "View job". Visited: muted "Visited" with a
 * check. Opens in a new tab (noopener/noreferrer) at once; onOpen records the visit alongside.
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
        "focus-ring inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg font-medium transition-colors",
        size === "sm" ? "px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        visit.visited ? "bg-slate-100 text-slate-500 ring-1 ring-inset ring-slate-200 hover:bg-slate-200 hover:text-slate-700" : VARIANTS.primary,
        className,
      )}
    >
      {visit.visited ? <CheckCircle2 className="size-3.5" aria-hidden /> : null}
      {visit.visited ? "Visited" : "View job"}
      <ExternalIcon className="size-3.5" aria-hidden />
    </a>
  );
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500">
      <Loader2 className="size-5 animate-spin" /> {label}
    </div>
  );
}

export function EmptyState({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      {icon && <div className="mb-3 text-slate-300">{icon}</div>}
      <p className="font-medium text-slate-700">{title}</p>
      {children && <div className="mt-1.5 max-w-md text-sm text-slate-500">{children}</div>}
    </div>
  );
}

export function ErrorBox({ message, details }: { message: string; details?: string[] }) {
  return (
    <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
      <p className="font-medium">{message}</p>
      {details && details.length > 0 && (
        <ul className="mt-2 list-disc space-y-0.5 pl-5 text-rose-700">
          {details.map((d) => (
            <li key={d}>{d}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export const inputClass =
  "block w-full rounded-lg border-0 bg-white px-3 py-2 text-sm text-slate-900 shadow-sm ring-1 ring-inset ring-slate-300 placeholder:text-slate-400 focus:ring-2 focus:ring-inset focus:ring-indigo-500";

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-xs font-medium text-slate-700">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
    </label>
  );
}
