import { cn } from "../../lib/format";

interface ScoreBadgeProps {
  score: number | null | undefined;
}

export function ScoreBadge({ score }: ScoreBadgeProps) {
  if (score === null || score === undefined || Number.isNaN(score)) {
    return <span className="text-[var(--fg-subtle)] text-xs">—</span>;
  }
  const s = Math.max(1, Math.min(99, Math.round(score)));
  const tone =
    s >= 75
      ? "bg-emerald-500/14 text-emerald-600 dark:text-emerald-300 border-emerald-500/30"
      : s >= 55
        ? "bg-sky-500/14 text-sky-600 dark:text-sky-300 border-sky-500/30"
        : s >= 35
          ? "bg-amber-500/14 text-amber-600 dark:text-amber-300 border-amber-500/30"
          : "bg-rose-500/12 text-rose-600 dark:text-rose-300 border-rose-500/25";

  return (
    <span
      className={cn(
        "inline-flex items-center justify-center min-w-[32px] px-2 py-0.5 rounded-full border font-mono text-[11px] font-semibold tabular-nums",
        tone
      )}
      title="Risk-Ayarlı Skor (1–99): Kategori medyanı farkı (%45) + Risk-ayarlı getiri (%35) + Max DD dayanımı (%20)"
    >
      {s}
    </span>
  );
}
