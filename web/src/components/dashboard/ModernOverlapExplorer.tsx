import { useMemo, useState } from "react";
import { ArrowLeftRight, CheckCircle2, Layers } from "lucide-react";
import type { XrayPair } from "../../lib/api";
import { cn } from "../../lib/format";

interface ModernOverlapExplorerProps {
  pairs: XrayPair[];
  onOpenFundDetail?: (code: string) => void;
  onSelectInstrument?: (key: string) => void;
}

function pairId(p: XrayPair): string {
  return [p.fund_a, p.fund_b].sort().join("|");
}

function overlapTone(pct: number): { bar: string; badge: string; label: string } {
  if (pct >= 40) {
    return {
      bar: "bg-rose-500",
      badge: "bg-rose-500/14 text-rose-600 dark:text-rose-300",
      label: "Yüksek",
    };
  }
  if (pct >= 18) {
    return {
      bar: "bg-amber-500",
      badge: "bg-amber-500/14 text-amber-700 dark:text-amber-300",
      label: "Orta",
    };
  }
  return {
    bar: "bg-sky-500",
    badge: "bg-sky-500/14 text-sky-600 dark:text-sky-300",
    label: "Düşük",
  };
}

/** Modern scannable ranked pair list + live shared holdings panel (replaces clunky N×N overlap grids). */
export function ModernOverlapExplorer({
  pairs,
  onOpenFundDetail,
  onSelectInstrument,
}: ModernOverlapExplorerProps) {
  const meaningful = useMemo(
    () =>
      [...pairs]
        .filter((p) => Number(p.overlap_pct ?? 0) >= 0.5)
        .sort((a, b) => Number(b.overlap_pct ?? 0) - Number(a.overlap_pct ?? 0)),
    [pairs]
  );

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [showAllPairs, setShowAllPairs] = useState(false);

  const activePair = useMemo(() => {
    if (!meaningful.length) return null;
    if (selectedId) {
      const hit = meaningful.find((p) => pairId(p) === selectedId);
      if (hit) return hit;
    }
    return meaningful[0];
  }, [meaningful, selectedId]);

  if (meaningful.length === 0) {
    return (
      <div className="p-5 rounded-2xl border border-emerald-500/20 bg-emerald-500/6 flex items-center gap-3 text-xs">
        <CheckCircle2 className="w-5 h-5 text-emerald-500 shrink-0" />
        <div>
          <div className="font-semibold text-[var(--fg)]">Fonlar arasında belirgin içerik çakışması yok</div>
          <div className="text-[var(--fg-muted)] mt-0.5">
            Ayrıştırılmış KAP portföy raporlarına göre açık fonların birbirinden bağımsız enstrümanlar taşıyor.
          </div>
        </div>
      </div>
    );
  }

  const visiblePairs = showAllPairs ? meaningful : meaningful.slice(0, 6);
  const sharedItems = (activePair?.top_shared ?? []) as Array<{
    canonical_id?: string;
    canonical_key?: string;
    ticker?: string;
    name?: string;
    raw_name?: string;
    weight_a?: number;
    weight_b?: number;
    min_weight?: number;
    min_weight_pct?: number;
    overlap_pct?: number;
    overlap_weight_pct?: number;
  }>;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      {/* Left: Ranked Overlap Pair Bars */}
      <div className="lg:col-span-6 space-y-2">
        <div className="flex items-center justify-between text-[11px] text-[var(--fg-subtle)] px-1">
          <span>Örtüşen Fon Çiftleri ({meaningful.length})</span>
          <span>Benzerlik %</span>
        </div>

        <div className="space-y-1.5">
          {visiblePairs.map((p) => {
            const id = pairId(p);
            const active = activePair ? pairId(activePair) === id : false;
            const pct = Number(p.overlap_pct ?? 0);
            const tone = overlapTone(pct);
            const cnt = p.shared_count ?? p.common_count ?? p.top_shared?.length ?? 0;

            return (
              <button
                key={id}
                type="button"
                onClick={() => setSelectedId(id)}
                className={cn(
                  "w-full text-left p-3 rounded-xl border transition-all cursor-pointer space-y-2",
                  active
                    ? "border-[var(--accent)] bg-[var(--accent-soft)]/50 shadow-sm"
                    : "border-[var(--border)] bg-[var(--surface-subtle)]/40 hover:bg-[var(--surface-hover)]/75"
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="font-mono font-bold text-xs text-[var(--fg)]">{p.fund_a}</span>
                    <ArrowLeftRight className="w-3 h-3 text-[var(--fg-subtle)] shrink-0" />
                    <span className="font-mono font-bold text-xs text-[var(--fg)]">{p.fund_b}</span>
                    {cnt > 0 && (
                      <span className="text-[10.5px] text-[var(--fg-subtle)] tabular-nums">
                        · {cnt} ortak
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0 tabular-nums">
                    <span className={cn("text-[10px] px-1.5 py-0.2 rounded-full font-semibold", tone.badge)}>
                      {tone.label}
                    </span>
                    <span className="font-mono font-bold text-xs text-[var(--fg)] w-12 text-right">
                      %{pct.toFixed(1).replace(".", ",")}
                    </span>
                  </div>
                </div>

                <div className="h-1.5 w-full rounded-full bg-[var(--surface)] overflow-hidden">
                  <div
                    className={cn("h-full rounded-full transition-all", tone.bar)}
                    style={{ width: `${Math.min(100, Math.max(3, pct))}%` }}
                  />
                </div>
              </button>
            );
          })}
        </div>

        {meaningful.length > 6 && (
          <button
            type="button"
            onClick={() => setShowAllPairs((v) => !v)}
            className="text-[11px] font-medium text-[var(--accent)] hover:underline px-1 cursor-pointer"
          >
            {showAllPairs ? "Daha az göster" : `Tümünü göster (+${meaningful.length - 6} çift)`}
          </button>
        )}
      </div>

      {/* Right: Shared Holdings Inspector for Active Pair */}
      {activePair && (
        <div className="lg:col-span-6 rounded-2xl border border-[var(--border)] bg-[var(--surface-subtle)]/35 overflow-hidden">
          <div className="px-4 py-3 border-b border-[var(--border)] flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs">
              <Layers className="w-3.5 h-3.5 text-[var(--accent)]" />
              <span className="font-semibold">Ortak Enstrümanlar:</span>
              <button
                type="button"
                onClick={() => onOpenFundDetail?.(activePair.fund_a)}
                className={cn(
                  "font-mono font-bold text-[var(--accent)]",
                  onOpenFundDetail && "hover:underline cursor-pointer"
                )}
              >
                {activePair.fund_a}
              </button>
              <span className="text-[var(--fg-subtle)]">↔</span>
              <button
                type="button"
                onClick={() => onOpenFundDetail?.(activePair.fund_b)}
                className={cn(
                  "font-mono font-bold text-[var(--accent)]",
                  onOpenFundDetail && "hover:underline cursor-pointer"
                )}
              >
                {activePair.fund_b}
              </button>
            </div>
            <span className="font-mono text-xs font-bold text-[var(--fg)] tabular-nums">
              %{Number(activePair.overlap_pct).toFixed(1).replace(".", ",")}
            </span>
          </div>

          {sharedItems.length === 0 ? (
            <div className="p-6 text-center text-xs text-[var(--fg-muted)]">
              Bu çift için detaylı ortak kalem listesi bulunamadı.
            </div>
          ) : (
            <div className="divide-y divide-[var(--border)] max-h-[270px] overflow-y-auto tabular-nums">
              <div className="px-4 py-1.5 bg-[var(--surface-subtle)]/65 text-[10px] uppercase tracking-wider text-[var(--fg-subtle)] grid grid-cols-12 gap-2">
                <span className="col-span-6">Enstrüman</span>
                <span className="col-span-2 text-right">{activePair.fund_a}</span>
                <span className="col-span-2 text-right">{activePair.fund_b}</span>
                <span className="col-span-2 text-right">Ortak</span>
              </div>
              {sharedItems.slice(0, 12).map((sh, i) => {
                const key = sh.canonical_key || sh.canonical_id || sh.ticker || "";
                const lbl = sh.ticker || sh.name || sh.raw_name || sh.canonical_id || "—";
                const sub = sh.name && sh.name !== lbl ? sh.name : null;
                const wa = Number(sh.weight_a ?? 0);
                const wb = Number(sh.weight_b ?? 0);
                const ov = Number(
                  sh.overlap_pct ??
                    sh.min_weight ??
                    sh.min_weight_pct ??
                    sh.overlap_weight_pct ??
                    Math.min(wa, wb)
                );
                const clickable = Boolean(onSelectInstrument && key);

                return (
                  <div
                    key={`${key}-${i}`}
                    onClick={() => clickable && onSelectInstrument!(key)}
                    className={cn(
                      "px-4 py-2 grid grid-cols-12 gap-2 items-center text-xs transition-colors",
                      clickable && "hover:bg-[var(--surface-hover)]/75 cursor-pointer"
                    )}
                  >
                    <div className="col-span-6 min-w-0">
                      <div className="font-semibold text-[var(--fg)] truncate">{lbl}</div>
                      {sub && <div className="text-[10.5px] text-[var(--fg-muted)] truncate">{sub}</div>}
                    </div>
                    <div className="col-span-2 text-right font-mono text-[var(--fg-muted)]">
                      %{wa.toFixed(1)}
                    </div>
                    <div className="col-span-2 text-right font-mono text-[var(--fg-muted)]">
                      %{wb.toFixed(1)}
                    </div>
                    <div className="col-span-2 text-right font-mono font-semibold text-[var(--accent)]">
                      %{ov.toFixed(1)}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
