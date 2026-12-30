import { cn, formatDate } from "../../lib/format";

interface FreshnessBadgeProps {
  latestDate?: string | null;
  marketDate?: string | null;
  hasTodayPrice?: boolean | null;
  isLiquidated?: boolean;
  showTodayLabel?: boolean;
  className?: string;
}

function daysBetween(olderIso: string, newerIso: string): number | null {
  const a = Date.parse(olderIso.slice(0, 10));
  const b = Date.parse(newerIso.slice(0, 10));
  if (Number.isNaN(a) || Number.isNaN(b)) return null;
  return Math.round((b - a) / 86_400_000);
}

/** Return today's expected TEFAS business day (Mon–Fri) in Europe/Istanbul timezone. */
export function expectedBusinessDayTR(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Istanbul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const y = Number(parts.find((p) => p.type === "year")?.value ?? "2026");
  const m = Number(parts.find((p) => p.type === "month")?.value ?? "1");
  const d = Number(parts.find((p) => p.type === "day")?.value ?? "1");
  const dt = new Date(Date.UTC(y, m - 1, d));
  const dow = dt.getUTCDay(); // 0=Sun, 6=Sat
  if (dow === 6) dt.setUTCDate(dt.getUTCDate() - 1);
  else if (dow === 0) dt.setUTCDate(dt.getUTCDate() - 2);
  return dt.toISOString().slice(0, 10);
}

function shortDayMonth(iso: string): string {
  const MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"];
  const m = Number(iso.slice(5, 7));
  const d = Number(iso.slice(8, 10));
  if (!m || !d) return iso;
  return `${d} ${MONTHS[m - 1] ?? ""}`;
}

/** Compact per-fund price freshness indicator dot / pill. */
export function FreshnessBadge({
  latestDate,
  marketDate,
  hasTodayPrice,
  isLiquidated = false,
  showTodayLabel = false,
  className,
}: FreshnessBadgeProps) {
  if (!latestDate) return null;

  const expectedBizDay = expectedBusinessDayTR();
  const latestIso = latestDate.slice(0, 10);
  const marketIso = marketDate ? marketDate.slice(0, 10) : null;
  const refForStale = marketIso ?? expectedBizDay;
  const staleGap = daysBetween(latestIso, refForStale);
  const isStale = isLiquidated || (staleGap !== null && staleGap > 10);

  if (isStale) {
    return (
      <span
        className={cn(
          "inline-flex items-center gap-1 px-1.5 py-0.2 rounded-full text-[9.5px] font-medium bg-[var(--surface-subtle)] text-[var(--fg-subtle)] border border-[var(--border)] whitespace-nowrap",
          className
        )}
        title={`Son fiyat ${formatDate(latestIso)} tarihli (pasif / tasfiye)`}
      >
        Pasif
      </span>
    );
  }

  // Truly up to date for today's expected Istanbul business day
  if (latestIso >= expectedBizDay) {
    return (
      <span
        className={cn("inline-flex items-center gap-1 whitespace-nowrap", className)}
        title={`Bugünün fiyatı güncel (${formatDate(latestIso)})`}
      >
        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 shrink-0" />
        {showTodayLabel && (
          <span className="text-[10.5px] font-medium text-[var(--positive)]">Güncel</span>
        )}
      </span>
    );
  }

  // Market itself has NOT published today's expected business day yet (e.g. early morning before TEFAS opens)
  const gapToExpected = daysBetween(latestIso, expectedBizDay);
  const marketAwaitingToday =
    (marketIso !== null && marketIso < expectedBizDay) ||
    (marketIso === null && gapToExpected !== null && gapToExpected <= 3 && hasTodayPrice !== false);

  if (marketAwaitingToday && hasTodayPrice !== false) {
    return (
      <span
        className={cn("inline-flex items-center gap-1 whitespace-nowrap", className)}
        title={`Son fiyat ${formatDate(latestIso)} tarihli · ${formatDate(expectedBizDay)} TEFAS fiyatları henüz yayınlanmadı (yayınlanınca otomatik çekilir)`}
      >
        <span className="w-1.5 h-1.5 rounded-full bg-sky-400 shrink-0" />
        {showTodayLabel && (
          <span className="text-[10.5px] font-medium text-sky-500 dark:text-sky-300">
            {shortDayMonth(expectedBizDay)} bekleniyor
          </span>
        )}
      </span>
    );
  }

  // Market has newer prices, this specific fund is lagging
  const lagDays = daysBetween(latestIso, marketIso ?? expectedBizDay);
  const label = lagDays !== null && lagDays > 0 ? `${lagDays}g` : "Gecikmeli";
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 px-1.5 py-0.2 rounded-full text-[9.5px] font-semibold bg-amber-500/12 text-[var(--warn)] border border-amber-500/25 whitespace-nowrap",
        className
      )}
      title={`Fiyat ${formatDate(latestIso)} tarihli — ${formatDate(marketIso ?? expectedBizDay)} fiyatı henüz yayınlanmadı`}
    >
      <span className="w-1 h-1 rounded-full bg-amber-400 shrink-0" />
      {label}
    </span>
  );
}
