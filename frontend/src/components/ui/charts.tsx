import clsx from "clsx";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Tooltip } from "./overlay";

export interface MeterRow {
  key: string;
  label: string;
  value: number;
  to?: string;        // optional filtered view for this row
}

/**
 * Meter list: one row per category with its name, count and a bar against the total. One hue
 * (magnitude, single series) on a same-ramp track, so no legend; names and figures are text-ink.
 * Each row has a tooltip with the share, and can link to the matching filtered list.
 */
export function MeterList({ rows, total, label, emptyText = "No data yet" }: {
  rows: MeterRow[];
  total: number;
  label: string;
  emptyText?: string;
}) {
  if (rows.length === 0 || total === 0) {
    return <p className="text-sm text-fg-subtle">{emptyText}</p>;
  }
  const sorted = [...rows].sort((a, b) => b.value - a.value || a.label.localeCompare(b.label));
  return (
    <ul aria-label={label} className="space-y-2.5">
      {sorted.map((r) => {
        const pct = Math.round((r.value / total) * 100);
        const body: ReactNode = (
          <>
            <div className="mb-1 flex items-baseline justify-between gap-3 text-[13px]">
              <span className="truncate text-fg-muted group-hover:text-fg">{r.label}</span>
              <span className="tabular-nums text-fg">{r.value}</span>
            </div>
            <div className="h-1.5 rounded-full bg-subtle" aria-hidden>
              <div
                className="h-full rounded-full bg-primary transition-[width] duration-500"
                style={{ width: `${Math.max(2, (r.value / total) * 100)}%` }}
              />
            </div>
          </>
        );
        return (
          <li key={r.key}>
            <Tooltip content={`${r.label}: ${r.value} of ${total} jobs (${pct}%)`} side="top">
              {r.to ? (
                <Link to={r.to} className="focus-ring group block rounded-md" aria-label={`${r.label}: ${r.value} jobs, ${pct}%`}>
                  {body}
                </Link>
              ) : (
                <div tabIndex={0} className={clsx("focus-ring group rounded-md")} aria-label={`${r.label}: ${r.value} jobs, ${pct}%`}>
                  {body}
                </div>
              )}
            </Tooltip>
          </li>
        );
      })}
    </ul>
  );
}
