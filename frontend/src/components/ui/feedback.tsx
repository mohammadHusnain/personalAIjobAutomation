import clsx from "clsx";
import { AlertTriangle, Info, Loader2, RotateCw } from "lucide-react";
import type { ReactNode } from "react";
import { Button } from "./button";

export function Spinner({ label = "Loading…", className }: { label?: string; className?: string }) {
  return (
    <div role="status" className={clsx("flex items-center justify-center gap-2 py-16 text-sm text-fg-subtle", className)}>
      <Loader2 className="size-4 animate-spin" aria-hidden /> {label}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={clsx("skeleton rounded-md", className)} />;
}

/** Skeleton shaped like a job row, so nothing jumps when the list arrives. */
export function JobRowSkeleton({ rows = 6 }: { rows?: number }) {
  return (
    <ul aria-busy="true" aria-label="Loading jobs" className="divide-y divide-border">
      {Array.from({ length: rows }, (_, i) => (
        <li key={i} className="flex items-center gap-4 px-4 py-4 sm:px-5">
          <Skeleton className="size-10 rounded-full" />
          <div className="flex-1 space-y-2">
            <Skeleton className="h-4 w-2/5" />
            <Skeleton className="h-3 w-3/5" />
          </div>
          <Skeleton className="hidden h-8 w-24 sm:block" />
        </li>
      ))}
    </ul>
  );
}

export function PageSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading page" className="space-y-6">
      <div className="space-y-2">
        <Skeleton className="h-7 w-56" />
        <Skeleton className="h-4 w-96 max-w-full" />
      </div>
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-24 rounded-card" />)}
      </div>
      <Skeleton className="h-72 rounded-card" />
    </div>
  );
}

export function EmptyState({ icon, title, children, action }: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      {icon && (
        <div className="mb-4 flex size-12 items-center justify-center rounded-full border border-border bg-subtle text-fg-subtle [&>svg]:size-5">
          {icon}
        </div>
      )}
      <p className="font-medium text-fg">{title}</p>
      {children && <div className="mt-1.5 max-w-md text-sm text-fg-muted">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

/** Error with optional details and a Retry action. */
export function ErrorState({ message, details, onRetry, compact = false }: {
  message: string;
  details?: string[];
  onRetry?: () => void;
  compact?: boolean;
}) {
  return (
    <div
      role="alert"
      className={clsx(
        "flex gap-3 rounded-card border border-danger/25 bg-danger-soft text-sm text-danger",
        compact ? "px-3.5 py-2.5" : "px-4 py-3.5",
      )}
    >
      <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="font-medium">{message}</p>
        {details && details.length > 0 && (
          <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-xs opacity-90">
            {details.slice(0, 10).map((d) => <li key={d}>{d}</li>)}
            {details.length > 10 && <li>…and {details.length - 10} more</li>}
          </ul>
        )}
      </div>
      {onRetry && (
        <Button size="sm" variant="secondary" onClick={onRetry} icon={<RotateCw className="size-3.5" />}>
          Retry
        </Button>
      )}
    </div>
  );
}

/** @deprecated kept for older imports */
export const ErrorBox = ErrorState;

export function Callout({ tone = "info", icon, title, children, action }: {
  tone?: "info" | "success" | "warning" | "danger" | "accent";
  icon?: ReactNode;
  title?: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
}) {
  const tones = {
    info: "border-info/20 bg-info-soft text-info",
    success: "border-success/20 bg-success-soft text-success",
    warning: "border-warning/25 bg-warning-soft text-warning",
    danger: "border-danger/25 bg-danger-soft text-danger",
    accent: "border-accent/20 bg-accent-soft text-accent",
  };
  return (
    <div className={clsx("flex flex-col gap-3 rounded-card border p-4 text-sm sm:flex-row sm:items-center", tones[tone])}>
      <div className="flex min-w-0 flex-1 gap-3">
        <span className="mt-0.5 shrink-0 [&>svg]:size-4">{icon ?? <Info />}</span>
        <div className="min-w-0">
          {title && <p className="font-medium">{title}</p>}
          {children && <div className={clsx("text-fg-muted", title && "mt-0.5")}>{children}</div>}
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
