import type { CalendarYearReturn } from "../../lib/api";
import { cn, formatPct, formatTLCompact, pnlColorClass } from "../../lib/format";

interface CalendarYearsStripProps {
  years?: CalendarYearReturn[];
  privacyMode: boolean;
}

/** Modern vertical yearly returns card with gradient bars and crisp year badges. */
export function CalendarYearsStrip({ years, privacyMode }: CalendarYearsStripProps) {
  if (!years || years.length === 0) return null;

  const sorted = [...years].reverse();
  const maxAbs = Math.max(1, ...sorted.map((y) => Math.abs(y.return_pct ?? 0)));

  return (
    <div className="card p-5 space-y-3.5">
      <div>
        <h2 className="text-sm font-semibold tracking-tight">Yıllık Performans</h2>
        <p className="text-[11px] text-[var(--fg-subtle)]">Takvim yılı bazında değer değişimi</p>
      </div>

      <div className="space-y-2.5 tabular-nums">
        {sorted.map((y) => {
          const pct = y.return_pct ?? 0;
          const isPos = pct >= 0;
          const barW = Math.max(6, Math.min(100, (Math.abs(pct) / maxAbs) * 100));
          return (
            <div
              key={y.year}
              className="grid grid-cols-[58px_1fr_auto] items-center gap-3 text-[12px]"
              title={
                y.price_estimated
                  ? "TEFAS 5 yıllık yayın sınırı öncesi için işlem fiyatları baz alındı"
                  : `Başlangıç: ${formatTLCompact(y.start_value_tl, privacyMode)} · Net giriş: ${formatTLCompact(y.net_flow_tl, privacyMode)}`
              }
            >
              <div className="flex items-center gap-1.5">
                <span
                  className={cn(
                    "font-mono text-[11px] font-semibold px-1.5 py-0.5 rounded-md",
                    y.in_progress
                      ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                      : "bg-[var(--surface-subtle)] text-[var(--fg-muted)]"
                  )}
                >
                  {y.year}
                </span>
                {y.price_estimated && <span className="text-[var(--warn)] text-[10px]">*</span>}
              </div>
              <div className="h-2 rounded-full bg-[var(--surface-subtle)] overflow-hidden">
                <div
                  className="h-full rounded-full transition-all duration-300"
                  style={{
                    width: `${barW}%`,
                    background: isPos
                      ? "linear-gradient(90deg, #10b981 0%, #2dd4bf 100%)"
                      : "linear-gradient(90deg, #e11d48 0%, #fb7185 100%)",
                  }}
                />
              </div>
              <div className="text-right min-w-[122px]">
                <span className={cn("font-semibold", pnlColorClass(y.return_pct))}>
                  {formatPct(y.return_pct)}
                </span>
                <span className="text-[10.5px] text-[var(--fg-subtle)] ml-2">
                  {y.gain_tl > 0 ? "+" : ""}
                  {formatTLCompact(y.gain_tl, privacyMode)}
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
