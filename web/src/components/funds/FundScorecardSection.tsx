import { AlertTriangle, CheckCircle2, Trophy, XCircle } from "lucide-react";
import type { FundScorecard } from "../../lib/api";
import { cn, formatPct, pnlColorClass } from "../../lib/format";

interface FundScorecardSectionProps {
  scorecard?: FundScorecard;
  categoryLabel?: string;
}

const BEAT_LABELS: Record<string, string> = {
  CPI_TR: "TÜFE (Enflasyon)",
  GOLD_TRY: "Gram Altın",
  USD_TRY: "USD / TRY",
  BIST100: "BIST 100",
  CATEGORY: "Kategori Medyanı",
};

function scoreRingColor(score: number): string {
  if (score >= 75) return "#10b981";
  if (score >= 55) return "#38bdf8";
  if (score >= 35) return "#f59e0b";
  return "#fb7185";
}

function ComponentBar({
  label,
  weight,
  value,
  hint,
}: {
  label: string;
  weight: number;
  value: number;
  hint?: string;
}) {
  const pct = Math.max(2, Math.min(100, value));
  const color = scoreRingColor(value);
  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-medium text-[var(--fg)]">
          {label}{" "}
          <span className="text-[10.5px] text-[var(--fg-subtle)] font-normal">(%{weight})</span>
        </span>
        <span className="font-mono font-semibold tabular-nums" style={{ color }}>
          {Math.round(value)}/100
        </span>
      </div>
      <div className="h-2 w-full rounded-full bg-[var(--surface-subtle)] overflow-hidden">
        <div
          className="h-full rounded-full transition-all duration-300"
          style={{ width: `${pct}%`, backgroundColor: color }}
        />
      </div>
      {hint && <div className="text-[10.5px] text-[var(--fg-subtle)]">{hint}</div>}
    </div>
  );
}

export function FundScorecardSection({ scorecard, categoryLabel }: FundScorecardSectionProps) {
  if (!scorecard) return null;
  const bd = scorecard.score_breakdown;
  const score = scorecard.score;
  const beatKeys = ["CPI_TR", "GOLD_TRY", "USD_TRY", "BIST100", "CATEGORY"];
  const hasBeats = beatKeys.some((k) => scorecard.beats?.[k]?.benchmark_ret_1y !== null && scorecard.beats?.[k]?.benchmark_ret_1y !== undefined);

  if (score === null && scorecard.sharpe_1y === null && !hasBeats) {
    return null;
  }

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
      {/* Left: Score Breakdown */}
      <div className="card p-5 xl:col-span-5 space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold tracking-tight">Puan Analizi & Sıralama</h2>
            <p className="text-[11px] text-[var(--fg-muted)] mt-0.5">
              Listede gördüğün 1–99 skorun şeffaf bileşenleri
            </p>
          </div>
          {scorecard.category_rank != null && scorecard.category_total > 0 && (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-indigo-500/12 border border-indigo-500/25 text-indigo-600 dark:text-indigo-300 text-[11px] font-semibold tabular-nums shrink-0">
              <Trophy className="w-3 h-3" />
              {categoryLabel ? `${categoryLabel} ` : ""}#{scorecard.category_rank} /{" "}
              {scorecard.category_total}
            </span>
          )}
        </div>

        {bd ? (
          <>
            <div className="flex items-center gap-4">
              <div
                className="w-18 h-18 rounded-2xl shrink-0 flex flex-col items-center justify-center border-2 tabular-nums shadow-sm"
                style={{
                  borderColor: scoreRingColor(bd.score),
                  backgroundColor: `${scoreRingColor(bd.score)}18`,
                }}
              >
                <span
                  className="font-display text-2xl font-bold leading-none"
                  style={{ color: scoreRingColor(bd.score) }}
                >
                  {bd.score}
                </span>
                <span className="text-[9.5px] uppercase tracking-wider text-[var(--fg-subtle)] mt-0.5">
                  / 99
                </span>
              </div>

              <div className="flex-1 space-y-2.5">
                <ComponentBar
                  label="Kategori Farkı"
                  weight={bd.excess_weight}
                  value={bd.excess_score}
                  hint={
                    bd.excess_vs_cat_pp != null && bd.cat_median_ret_1y != null
                      ? `Medyan %${bd.cat_median_ret_1y.toFixed(1)} · Fark ${bd.excess_vs_cat_pp >= 0 ? "+" : ""}${bd.excess_vs_cat_pp.toFixed(1)} puan`
                      : undefined
                  }
                />
                <ComponentBar
                  label="Risk-Ayarlı Verim"
                  weight={bd.rar_weight}
                  value={bd.rar_score}
                />
                <ComponentBar
                  label="Düşüş Dayanımı"
                  weight={bd.dd_weight}
                  value={bd.dd_score}
                />
              </div>
            </div>

            {(bd.strengths.length > 0 || bd.weaknesses.length > 0) && (
              <div className="pt-3 border-t border-[var(--border)] space-y-1.5 text-[11.5px]">
                {bd.strengths.map((s, i) => (
                  <div key={`st-${i}`} className="flex items-start gap-2 text-[var(--positive)]">
                    <CheckCircle2 className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                    <span className="text-[var(--fg)]">{s}</span>
                  </div>
                ))}
                {bd.weaknesses.map((w, i) => (
                  <div key={`wk-${i}`} className="flex items-start gap-2 text-[var(--warn)]">
                    <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                    <span className="text-[var(--fg-muted)]">{w}</span>
                  </div>
                ))}
              </div>
            )}
          </>
        ) : (
          <div className="py-6 text-xs text-[var(--fg-muted)]">
            Skor hesabı için en az 1 yıllık fiyat geçmişi gerekiyor.
          </div>
        )}
      </div>

      {/* Right: Risk-Return Criteria + 1Y Beats + Calendar Years */}
      <div className="card p-5 xl:col-span-7 space-y-4">
        <div>
          <h2 className="text-sm font-semibold tracking-tight">Performans Karnesi</h2>
          <p className="text-[11px] text-[var(--fg-muted)] mt-0.5">
            Son 1 yıl risk-ayarlı verim kriterleri ve kıyaslama sınavı
          </p>
        </div>

        {/* Key Criteria Tiles */}
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 tabular-nums">
          <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/75 border border-[var(--border)]">
            <div className="text-[10.5px] text-[var(--fg-subtle)]">Sharpe (1Y)</div>
            <div className={cn("text-base font-bold mt-0.5", pnlColorClass(scorecard.sharpe_1y))}>
              {scorecard.sharpe_1y != null ? scorecard.sharpe_1y.toFixed(2) : "—"}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/75 border border-[var(--border)]">
            <div className="text-[10.5px] text-[var(--fg-subtle)]">Sortino (1Y)</div>
            <div className={cn("text-base font-bold mt-0.5", pnlColorClass(scorecard.sortino_1y))}>
              {scorecard.sortino_1y != null ? scorecard.sortino_1y.toFixed(2) : "—"}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/75 border border-[var(--border)]">
            <div className="text-[10.5px] text-[var(--fg-subtle)]">Pozitif Gün</div>
            <div className="text-base font-bold mt-0.5 text-[var(--fg)]">
              {scorecard.positive_days_pct != null
                ? `%${scorecard.positive_days_pct.toFixed(0)}`
                : "—"}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20">
            <div className="text-[10.5px] text-emerald-600 dark:text-emerald-300">En İyi Ay</div>
            <div className="text-sm font-bold mt-0.5 text-[var(--positive)]">
              {scorecard.best_month ? formatPct(scorecard.best_month.return_pct) : "—"}
            </div>
            {scorecard.best_month && (
              <div className="text-[10px] text-[var(--fg-subtle)]">{scorecard.best_month.month}</div>
            )}
          </div>
          <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/20">
            <div className="text-[10.5px] text-rose-600 dark:text-rose-300">En Kötü Ay</div>
            <div className="text-sm font-bold mt-0.5 text-[var(--negative)]">
              {scorecard.worst_month ? formatPct(scorecard.worst_month.return_pct) : "—"}
            </div>
            {scorecard.worst_month && (
              <div className="text-[10px] text-[var(--fg-subtle)]">{scorecard.worst_month.month}</div>
            )}
          </div>
        </div>

        {/* 1Y Benchmark Beat Grid */}
        {hasBeats && (
          <div className="space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
              1 Yılda Neyi Geçti?
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 tabular-nums">
              {beatKeys.map((k) => {
                const entry = scorecard.beats?.[k];
                if (!entry || entry.benchmark_ret_1y == null) return null;
                const won = entry.beat === true;
                return (
                  <div
                    key={k}
                    className={cn(
                      "flex items-center justify-between gap-2 px-3 py-2 rounded-xl border text-xs",
                      won
                        ? "bg-emerald-500/8 border-emerald-500/25"
                        : "bg-rose-500/6 border-rose-500/20"
                    )}
                  >
                    <div className="min-w-0">
                      <div className="font-medium text-[var(--fg)] truncate">{BEAT_LABELS[k]}</div>
                      <div className="text-[10.5px] text-[var(--fg-subtle)]">
                        Kıyas: {formatPct(entry.benchmark_ret_1y)}
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      <div
                        className={cn(
                          "inline-flex items-center gap-1 font-semibold text-[11px]",
                          won ? "text-[var(--positive)]" : "text-[var(--negative)]"
                        )}
                      >
                        {won ? (
                          <CheckCircle2 className="w-3.5 h-3.5" />
                        ) : (
                          <XCircle className="w-3.5 h-3.5" />
                        )}
                        {entry.diff_pp != null
                          ? `${entry.diff_pp >= 0 ? "+" : ""}${entry.diff_pp.toFixed(1)}p`
                          : won
                            ? "Geçti"
                            : "Altında"}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Yearly Return Strip */}
        {scorecard.calendar_years.length > 0 && (
          <div className="space-y-1.5 pt-1">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
              Takvim Yılı Getirileri
            </div>
            <div className="flex flex-wrap gap-2 tabular-nums">
              {scorecard.calendar_years.map((cy) => (
                <div
                  key={cy.year}
                  className="px-2.5 py-1.5 rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)]/55 text-xs flex items-center gap-2"
                >
                  <span className="font-mono text-[11px] text-[var(--fg-muted)]">
                    {cy.year}
                    {cy.in_progress ? "*" : ""}
                  </span>
                  <span className={cn("font-semibold", pnlColorClass(cy.return_pct))}>
                    {formatPct(cy.return_pct)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
