import { useEffect, useState } from "react";
import { ArrowDownRight, ArrowRight, ArrowUpRight, Plus, Shield, Sparkles, Upload } from "lucide-react";
import { AllocationBarCard } from "../components/dashboard/AllocationBarCard";
import { CalendarYearsStrip } from "../components/dashboard/CalendarYearsStrip";
import { PortfolioHeroCard, type HeroRangeKey } from "../components/dashboard/PortfolioHeroCard";
import { PortfolioScopeControls } from "../components/dashboard/PortfolioScopeControls";
import { PortfolioScorecardView } from "../components/dashboard/PortfolioScorecardView";
import { PortfolioSummaryBand } from "../components/dashboard/PortfolioSummaryBand";
import { PositionsTable } from "../components/dashboard/PositionsTable";
import {
  api,
  type BenchmarkComparison,
  type Portfolio,
  type PortfolioScorecard,
  type PortfolioSummary,
  type Position,
  type WatchlistResponse,
} from "../lib/api";
import { cn, formatDate, formatPct, formatTLCompact, pnlColorClass } from "../lib/format";

export type RangeKey = HeroRangeKey;

export function computeRangeStart(range: RangeKey): string | undefined {
  if (range === "ALL") return undefined;
  const now = new Date();
  if (range === "YTD") return `${now.getFullYear()}-01-01`;
  const days = range === "1M" ? 30 : range === "3M" ? 90 : range === "6M" ? 180 : 365;
  now.setDate(now.getDate() - days);
  return now.toISOString().slice(0, 10);
}

interface DashboardPageProps {
  portfolios: Portfolio[];
  selectedPortfolio: string | null;
  onSelectPortfolio: (name: string | null) => void;
  onCreatePortfolio: (name: string, description: string) => Promise<void>;
  onOpenPortfolioSettings: () => void;
  ipsBreaches: number;
  summary: PortfolioSummary | null;
  benchmarks: BenchmarkComparison | null;
  mode: "gross" | "net";
  onModeChange: (m: "gross" | "net") => void;
  privacyMode: boolean;
  dark: boolean;
  range: RangeKey;
  onRangeChange: (r: RangeKey) => void;
  onSelectPosition: (pos: Position) => void;
  onOpenFundDetail: (code: string) => void;
  onSelectInstrument?: (key: string) => void;
  onOpenWatchlist: () => void;
  watchlistPreview?: WatchlistResponse | null;
  onOpenQuickTrade: () => void;
  onGoTransactions: () => void;
}

export function DashboardPage({
  portfolios,
  selectedPortfolio,
  onSelectPortfolio,
  onCreatePortfolio,
  onOpenPortfolioSettings,
  ipsBreaches,
  summary,
  benchmarks,
  mode,
  onModeChange,
  privacyMode,
  dark,
  range,
  onRangeChange,
  onSelectPosition,
  onOpenFundDetail,
  onSelectInstrument,
  onOpenWatchlist,
  watchlistPreview,
  onOpenQuickTrade,
  onGoTransactions,
}: DashboardPageProps) {
  const [subTab, setSubTab] = useState<"overview" | "scorecard">("overview");
  const [scorecard, setScorecard] = useState<PortfolioScorecard | null>(null);
  const [loadingScorecard, setLoadingScorecard] = useState(false);
  const [moversPeriod, setMoversPeriod] = useState<"day" | "month" | "total">("total");

  useEffect(() => {
    if (!summary || (summary.positions?.length ?? 0) === 0) {
      setScorecard(null);
      return;
    }
    let alive = true;
    setLoadingScorecard(true);
    api
      .getPortfolioScorecard(selectedPortfolio, mode)
      .then((res) => {
        if (alive) setScorecard(res);
      })
      .catch(() => {})
      .finally(() => {
        if (alive) setLoadingScorecard(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedPortfolio, mode, summary?.as_of_date, summary?.total_market_value_tl]);

  if (summary === null) {
    return (
      <div className="space-y-5 animate-pulse" aria-label="Portföy yükleniyor">
        <div className="flex items-end justify-between gap-3">
          <div className="space-y-2">
            <div className="h-6 w-48 rounded-lg bg-[var(--surface-subtle)]" />
            <div className="h-3.5 w-64 rounded bg-[var(--surface-subtle)]" />
          </div>
          <div className="h-9 w-28 rounded-lg bg-[var(--surface-subtle)]" />
        </div>

        <div className="card p-5 grid grid-cols-2 lg:grid-cols-4 gap-5">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="space-y-2">
              <div className="h-3 w-24 rounded bg-[var(--surface-subtle)]" />
              <div className="h-7 w-36 rounded-md bg-[var(--surface-subtle)]" />
              <div className="h-3 w-20 rounded bg-[var(--surface-subtle)]" />
            </div>
          ))}
        </div>

        <div className="card overflow-hidden">
          <div className="px-5 py-4 border-b border-[var(--border)] flex items-center justify-between">
            <div className="space-y-2">
              <div className="h-4 w-28 rounded bg-[var(--surface-subtle)]" />
              <div className="h-3 w-48 rounded bg-[var(--surface-subtle)]" />
            </div>
            <div className="h-7 w-56 rounded-lg bg-[var(--surface-subtle)]" />
          </div>
          <div className="p-5">
            <div className="h-[265px] w-full rounded-xl bg-[var(--surface-subtle)]/70" />
          </div>
        </div>
      </div>
    );
  }

  const allPositions = summary.positions ?? [];

  if (allPositions.length === 0) {
    return (
      <div className="max-w-lg mx-auto mt-16 card p-8 text-center space-y-4">
        <h1 className="text-lg font-semibold tracking-tight">Portföy oluşturulmaya hazır</h1>
        <p className="text-xs text-[var(--fg-muted)] leading-relaxed">
          Kişisel veriler yalnızca bu cihazda (<code className="font-mono">portfolio.sqlite</code>)
          saklanır. CSV aktararak veya ilk alış işlemini ekleyerek başlayabilirsin.
        </p>
        <div className="flex flex-wrap items-center justify-center gap-2 pt-2">
          <button type="button" className="btn-primary" onClick={onGoTransactions}>
            <Upload className="w-3.5 h-3.5" />
            CSV İçe Aktar
          </button>
          <button type="button" className="btn-ghost" onClick={onOpenQuickTrade}>
            <Plus className="w-3.5 h-3.5" />
            Yeni İşlem
          </button>
        </div>
      </div>
    );
  }

  const openCount =
    summary.open_positions_count ?? allPositions.filter((p) => p.open_units > 1e-6).length;
  const closedCount =
    summary.closed_positions_count ?? allPositions.filter((p) => p.open_units <= 1e-6).length;
  const realizedPnl =
    mode === "net" ? summary.realized_net_pnl_tl : summary.realized_gross_pnl_tl;
  const wl = watchlistPreview && watchlistPreview.count > 0 ? watchlistPreview : null;

  const attrList = scorecard?.attribution?.[moversPeriod] ?? [];
  const topGainers = attrList.filter((x) => x.pnl_tl > 0).slice(0, 3);
  const topDraggers = [...attrList]
    .filter((x) => x.pnl_tl < 0)
    .sort((a, b) => a.pnl_tl - b.pnl_tl)
    .slice(0, 3);

  return (
    <div className="space-y-5">
      {/* Calm Header + Quick Health Pills + 2-Tab Navigation */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-xl font-semibold tracking-tight">{summary.portfolio}</h1>
              {scorecard?.score != null && (
                <button
                  type="button"
                  onClick={() => setSubTab("scorecard")}
                  className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[var(--accent-soft)] text-[var(--accent)] text-[11px] font-semibold tabular-nums hover:opacity-90 cursor-pointer transition-opacity"
                  title="Portföy sağlık karnesini aç"
                >
                  <Sparkles className="w-3 h-3" />
                  Skor {scorecard.score}
                </button>
              )}
              {scorecard?.risk_profile?.display_spk_risk != null && (
                <button
                  type="button"
                  onClick={() => setSubTab("scorecard")}
                  className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--fg-muted)] hover:text-[var(--fg)] text-[11px] font-medium tabular-nums cursor-pointer transition-colors"
                  title="SPK eşdeğer portföy risk profilini gör"
                >
                  <Shield className="w-3 h-3" />
                  Risk {scorecard.risk_profile.display_spk_risk}/7
                </button>
              )}
            </div>
            <p className="text-xs text-[var(--fg-muted)] tabular-nums">
              {openCount} açık pozisyon · {closedCount} kapanmış · Son değerleme{" "}
              {formatDate(summary.as_of_date)}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <PortfolioScopeControls
              portfolios={portfolios}
              selectedPortfolio={selectedPortfolio}
              onSelectPortfolio={onSelectPortfolio}
              onCreatePortfolio={onCreatePortfolio}
              onOpenPortfolioSettings={onOpenPortfolioSettings}
              ipsBreaches={ipsBreaches}
              mode={mode}
              onModeChange={onModeChange}
            />
            <button type="button" onClick={onOpenQuickTrade} className="btn-primary py-1.5 text-xs">
              <Plus className="w-3.5 h-3.5" />
              İşlem Ekle
            </button>
          </div>
        </div>

        {/* Clean 2-tab Progressive Disclosure Bar */}
        <div className="flex items-center gap-6 border-b border-[var(--border)]">
          <button
            type="button"
            onClick={() => setSubTab("overview")}
            className={cn("tab-line", subTab === "overview" && "tab-line-active")}
          >
            Genel Bakış
          </button>
          <button
            type="button"
            onClick={() => setSubTab("scorecard")}
            className={cn("tab-line", subTab === "scorecard" && "tab-line-active")}
          >
            <span>Karne & X-Ray</span>
            {scorecard?.radar_insights &&
              scorecard.radar_insights.some((i) => i.severity === "warn") && (
                <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
              )}
          </button>
        </div>
      </div>

      {/* Tier 1: Unified Editorial Summary Band (always visible) */}
      <PortfolioSummaryBand
        summary={summary}
        benchmarks={benchmarks}
        mode={mode}
        privacyMode={privacyMode}
      />

      {subTab === "scorecard" ? (
        <PortfolioScorecardView
          scorecard={scorecard}
          loading={loadingScorecard}
          privacyMode={privacyMode}
          dark={dark}
          onOpenFundDetail={onOpenFundDetail}
          onSelectInstrument={onSelectInstrument}
        />
      ) : (
        <>
          {/* Tier 2: Full-width Performance Canvas */}
          <PortfolioHeroCard
            summary={summary}
            benchmarks={benchmarks}
            mode={mode}
            privacyMode={privacyMode}
            dark={dark}
            range={range}
            onRangeChange={onRangeChange}
          />

          {/* Compact Movers Glance (Top 3 Carriers vs Top 3 Draggers) */}
          {(topGainers.length > 0 || topDraggers.length > 0) && (
            <div className="card p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <h2 className="text-xs font-semibold tracking-tight">
                    Portföyü Taşıyanlar & Aşağı Çekenler
                  </h2>
                  <div className="seg-group">
                    {(
                      [
                        ["day", "Bugün"],
                        ["month", "1A"],
                        ["total", "Toplam"],
                      ] as const
                    ).map(([k, lbl]) => (
                      <button
                        key={k}
                        type="button"
                        onClick={() => setMoversPeriod(k)}
                        className={cn(
                          "seg-btn px-2 py-0.5 text-[10.5px]",
                          moversPeriod === k && "seg-btn-active"
                        )}
                      >
                        {lbl}
                      </button>
                    ))}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setSubTab("scorecard")}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
                >
                  Tüm Karne & X-Ray <ArrowRight className="w-3 h-3" />
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 tabular-nums">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[10.5px] font-semibold text-emerald-600 dark:text-emerald-300 inline-flex items-center gap-0.5 mr-1">
                    <ArrowUpRight className="w-3.5 h-3.5" /> Taşıyanlar
                  </span>
                  {topGainers.length === 0 ? (
                    <span className="text-[11px] text-[var(--fg-subtle)]">—</span>
                  ) : (
                    topGainers.map((g) => (
                      <button
                        key={g.fund_code}
                        type="button"
                        onClick={() => onOpenFundDetail(g.fund_code)}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/20 text-[11px] hover:bg-emerald-500/16 cursor-pointer transition-colors"
                      >
                        <span className="font-mono font-bold text-[var(--fg)]">{g.fund_code}</span>
                        <span className="text-[var(--positive)] font-semibold">
                          +{formatTLCompact(g.pnl_tl, privacyMode)}
                        </span>
                        <span className="text-[10px] text-[var(--fg-muted)]">
                          (+{g.impact_pp.toFixed(1)}p)
                        </span>
                      </button>
                    ))
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[10.5px] font-semibold text-rose-600 dark:text-rose-300 inline-flex items-center gap-0.5 mr-1">
                    <ArrowDownRight className="w-3.5 h-3.5" /> Düşürenler
                  </span>
                  {topDraggers.length === 0 ? (
                    <span className="text-[11px] text-[var(--fg-subtle)]">Negatif katkı yok</span>
                  ) : (
                    topDraggers.map((d) => (
                      <button
                        key={d.fund_code}
                        type="button"
                        onClick={() => onOpenFundDetail(d.fund_code)}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-rose-500/10 border border-rose-500/20 text-[11px] hover:bg-rose-500/16 cursor-pointer transition-colors"
                      >
                        <span className="font-mono font-bold text-[var(--fg)]">{d.fund_code}</span>
                        <span className="text-[var(--negative)] font-semibold">
                          {formatTLCompact(d.pnl_tl, privacyMode)}
                        </span>
                        <span className="text-[10px] text-[var(--fg-muted)]">
                          ({d.impact_pp.toFixed(1)}p)
                        </span>
                      </button>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Tier 3: Balanced 2-Column Workspace */}
          <div className="space-y-5">
            <div className="min-w-0">
              <PositionsTable
                positions={allPositions}
                openCount={openCount}
                closedCount={closedCount}
                netCashInvestedTl={summary.net_cash_invested_tl ?? summary.total_cost_basis_tl}
                realizedPnlTl={realizedPnl}
                mode={mode}
                privacyMode={privacyMode}
                onSelectPosition={onSelectPosition}
                onOpenFundDetail={onOpenFundDetail}
              />
            </div>

            <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,320px),1fr))] gap-4 items-start">
              <AllocationBarCard
                breakdown={summary.breakdown}
                lookthrough={scorecard?.lookthrough_exposure}
                privacyMode={privacyMode}
                dark={dark}
              />
              <CalendarYearsStrip years={benchmarks?.calendar_years} privacyMode={privacyMode} />

              {wl && (
                <div className="card p-4 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <div>
                      <h2 className="text-xs font-semibold tracking-tight">İzleme Listesi</h2>
                      <div className="text-[10.5px] text-[var(--fg-subtle)] tabular-nums">
                        {wl.count} fon · Ort.{" "}
                        <span className={pnlColorClass(wl.summary.avg_ret_1d)}>
                          {formatPct(wl.summary.avg_ret_1d)}
                        </span>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={onOpenWatchlist}
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
                    >
                      Tümü <ArrowRight className="w-3 h-3" />
                    </button>
                  </div>

                  <div className="divide-y divide-[var(--border)]">
                    {wl.items.slice(0, 4).map((item) => (
                      <button
                        key={item.fund_code}
                        type="button"
                        onClick={() => onOpenFundDetail(item.fund_code)}
                        className="w-full py-2 flex items-center justify-between gap-2 text-left hover:bg-[var(--surface-subtle)]/50 -mx-1 px-1 rounded cursor-pointer"
                      >
                        <div className="min-w-0">
                          <div className="text-xs font-mono font-semibold">{item.fund_code}</div>
                          <div className="text-[10.5px] text-[var(--fg-subtle)] truncate max-w-[175px]">
                            {item.title}
                          </div>
                        </div>
                        <span
                          className={cn(
                            "text-xs font-medium tabular-nums shrink-0",
                            pnlColorClass(item.ret_1d)
                          )}
                        >
                          {formatPct(item.ret_1d)}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
