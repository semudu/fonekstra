import { cn } from "../../lib/format";

interface RiskBarProps {
  value: number | null | undefined;
  source?: string;
  compact?: boolean;
}

function barColor(level: number): string {
  if (level <= 2) return "#10b981";
  if (level <= 4) return "#f59e0b";
  if (level === 5) return "#f97316";
  return "#f43f5e";
}

export function RiskBar({ value, source, compact = false }: RiskBarProps) {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return <span className="text-[var(--fg-subtle)] text-xs">—</span>;
  }
  const level = Math.max(1, Math.min(7, Math.round(value)));
  const color = barColor(level);
  const title =
    source === "official"
      ? `Resmi TEFAS/KAP SPK Risk Değeri (${level}/7)`
      : `Tahmini SPK Risk Değeri (${level}/7 · 1Y volatilite SRRI bandı)`;

  return (
    <span
      className="inline-flex items-center gap-1.5 tabular-nums whitespace-nowrap"
      title={title}
    >
      <span
        className={cn("font-semibold", compact ? "text-[11px]" : "text-xs")}
        style={{ color }}
      >
        {level}
      </span>
      <span className="inline-flex items-center gap-[2.5px]" aria-label={`Risk ${level}/7`}>
        {[1, 2, 3, 4, 5, 6, 7].map((idx) => (
          <span
            key={idx}
            className={cn(
              "rounded-full transition-colors",
              compact ? "w-[3px] h-2.5" : "w-[3.5px] h-3",
              idx > level && "bg-[var(--border-strong)]/40"
            )}
            style={idx <= level ? { backgroundColor: color } : undefined}
          />
        ))}
      </span>
    </span>
  );
}
