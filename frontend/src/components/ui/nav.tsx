import clsx from "clsx";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { m as motion } from "motion/react";
import { Tabs as RTabs } from "radix-ui";
import { useId, type ReactNode } from "react";
import { IconButton } from "./button";

export interface TabItem {
  value: string;
  label: ReactNode;
  count?: number;
}

/**
 * Underlined tabs with a sliding indicator. Content is rendered by the caller (the value usually
 * lives in the URL), so only the accessible tab list is provided here.
 */
export function Tabs({ value, onChange, items, label }: {
  value: string;
  onChange: (value: string) => void;
  items: TabItem[];
  label: string;
}) {
  const layoutId = useId();
  return (
    <RTabs.Root value={value} onValueChange={onChange}>
      <RTabs.List aria-label={label} className="-mx-1 flex gap-1 overflow-x-auto border-b border-border px-1">
        {items.map((t) => {
          const active = t.value === value;
          return (
            <RTabs.Trigger
              key={t.value}
              value={t.value}
              className={clsx(
                "focus-ring relative flex shrink-0 items-center gap-2 rounded-t-md px-3 pb-2.5 pt-2 text-sm font-medium transition-colors",
                active ? "text-fg" : "text-fg-subtle hover:text-fg",
              )}
            >
              {t.label}
              {t.count !== undefined && (
                <span className={clsx("rounded-full px-1.5 text-[11px] tabular-nums", active ? "bg-accent-soft text-accent" : "bg-subtle text-fg-subtle")}>
                  {t.count}
                </span>
              )}
              {active && (
                <motion.span
                  layoutId={layoutId}
                  className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-primary"
                  transition={{ type: "spring", stiffness: 500, damping: 40 }}
                />
              )}
            </RTabs.Trigger>
          );
        })}
      </RTabs.List>
    </RTabs.Root>
  );
}

/** Pill segmented control (small mutually exclusive choices, e.g. Daily / Weekly). */
export function Segmented<T extends string>({ value, onChange, options, label }: {
  value: T;
  onChange: (value: T) => void;
  options: { value: T; label: ReactNode }[];
  label: string;
}) {
  const layoutId = useId();
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-control border border-border bg-subtle p-0.5">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(o.value)}
            className={clsx("focus-ring relative rounded-[5px] px-3 py-1 text-[13px] font-medium transition-colors", active ? "text-fg" : "text-fg-subtle hover:text-fg")}
          >
            {active && (
              <motion.span
                layoutId={layoutId}
                className="absolute inset-0 rounded-[5px] border border-border bg-surface shadow-card"
                transition={{ type: "spring", stiffness: 500, damping: 40 }}
              />
            )}
            <span className="relative">{o.label}</span>
          </button>
        );
      })}
    </div>
  );
}

function pageList(page: number, pages: number): (number | "gap")[] {
  if (pages <= 7) return Array.from({ length: pages }, (_, i) => i + 1);
  const set = new Set([1, pages, page - 1, page, page + 1].filter((p) => p >= 1 && p <= pages));
  const sorted = [...set].sort((a, b) => a - b);
  const out: (number | "gap")[] = [];
  sorted.forEach((p, i) => {
    if (i > 0 && p - sorted[i - 1] > 1) out.push("gap");
    out.push(p);
  });
  return out;
}

/** 1-based pagination with ellipses; the current page is announced. */
export function Pagination({ page, pages, onChange, total, pageSize }: {
  page: number;
  pages: number;
  onChange: (page: number) => void;
  total?: number;
  pageSize?: number;
}) {
  if (pages <= 1) return null;
  const from = total !== undefined && pageSize ? (page - 1) * pageSize + 1 : null;
  const to = total !== undefined && pageSize ? Math.min(total, page * pageSize) : null;
  return (
    <nav aria-label="Pagination" className="flex flex-col items-center justify-between gap-3 border-t border-border px-4 py-3 text-sm sm:flex-row sm:px-5">
      <p className="text-xs text-fg-subtle" aria-live="polite">
        {from !== null ? `${from}–${to} of ${total}` : `Page ${page} of ${pages}`}
      </p>
      <div className="flex items-center gap-1">
        <IconButton label="Previous page" size="sm" variant="ghost" disabled={page <= 1} onClick={() => onChange(page - 1)}>
          <ChevronLeft className="size-4" />
        </IconButton>
        {pageList(page, pages).map((p, i) =>
          p === "gap" ? (
            <span key={`g${i}`} className="px-1 text-fg-subtle">…</span>
          ) : (
            <button
              key={p}
              type="button"
              aria-current={p === page ? "page" : undefined}
              onClick={() => onChange(p)}
              className={clsx(
                "focus-ring h-8 min-w-8 rounded-control px-2 text-[13px] tabular-nums transition-colors",
                p === page ? "bg-primary font-semibold text-primary-fg" : "text-fg-muted hover:bg-subtle hover:text-fg",
              )}
            >
              {p}
            </button>
          ),
        )}
        <IconButton label="Next page" size="sm" variant="ghost" disabled={page >= pages} onClick={() => onChange(page + 1)}>
          <ChevronRight className="size-4" />
        </IconButton>
      </div>
    </nav>
  );
}
