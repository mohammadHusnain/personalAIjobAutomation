import clsx from "clsx";

function toneVar(score: number): string {
  if (score >= 80) return "var(--success)";
  if (score >= 65) return "var(--warning)";
  if (score >= 50) return "var(--fg-subtle)";
  return "var(--danger)";
}

/**
 * Match score ring. A Claude score draws a solid arc; without one, the keyword pre-score is
 * shown dashed and labelled "pre" so it is never mistaken for an AI score.
 */
export function ScoreRing({ score, preScore, size = "md" }: {
  score: number | null;
  preScore?: number;
  size?: "sm" | "md" | "lg";
}) {
  const ai = score !== null && score !== undefined;
  const value = Math.max(0, Math.min(100, Math.round(ai ? score! : preScore ?? 0)));
  const px = size === "lg" ? 64 : size === "sm" ? 34 : 42;
  const stroke = size === "lg" ? 5 : 3.5;
  const r = (px - stroke) / 2;
  const c = 2 * Math.PI * r;
  const label = ai ? `Claude match score ${value} of 100` : `Keyword pre-score ${value} of 100, not scored by Claude yet`;
  return (
    <span
      role="img"
      aria-label={label}
      title={ai ? "Claude match score" : "Keyword pre-score — not scored by Claude yet"}
      className="relative inline-flex shrink-0 items-center justify-center"
      style={{ width: px, height: px }}
    >
      <svg width={px} height={px} viewBox={`0 0 ${px} ${px}`} className="-rotate-90" aria-hidden>
        <circle cx={px / 2} cy={px / 2} r={r} fill="none" stroke="var(--border)" strokeWidth={stroke} />
        <circle
          cx={px / 2}
          cy={px / 2}
          r={r}
          fill="none"
          stroke={toneVar(value)}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={ai ? `${(value / 100) * c} ${c}` : `2 3`}
          strokeOpacity={ai ? 1 : 0.9}
          style={!ai ? undefined : { transition: "stroke-dasharray 400ms var(--ease-out-soft)" }}
        />
      </svg>
      <span className="absolute inset-0 flex flex-col items-center justify-center leading-none">
        <span className={clsx("font-semibold tabular-nums text-fg", size === "lg" ? "text-lg" : size === "sm" ? "text-[11px]" : "text-[13px]")}>
          {value}
        </span>
        {!ai && <span className="mt-0.5 text-[8px] font-medium uppercase tracking-wide text-fg-subtle">pre</span>}
      </span>
    </span>
  );
}

/** @deprecated name kept for older imports */
export const ScoreBadge = ({ score, preScore, large = false }: { score: number | null; preScore?: number; large?: boolean }) => (
  <ScoreRing score={score} preScore={preScore} size={large ? "lg" : "md"} />
);

/** Thin horizontal meter used for score dimensions. */
export function Meter({ value, label }: { value: number; label: string }) {
  const v = Math.max(0, Math.min(100, value));
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs">
        <span className="font-medium text-fg-muted">{label}</span>
        <span className="tabular-nums text-fg-subtle">{Math.round(v)}</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-subtle" role="meter" aria-valuenow={Math.round(v)} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
        <div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${v}%`, background: toneVar(v) }} />
      </div>
    </div>
  );
}
