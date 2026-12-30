import { RotateCcw, X } from "lucide-react";
import type { BenchmarkThresholds, CategoryCount } from "../../lib/api";
import { cn, formatPct } from "../../lib/format";

export type TriState = "any" | "yes" | "no";

export interface ScreenerFilterState {
  scope: "YAT" | "EMK" | "BYF" | "ALL" | "LIQUIDATED";
  category: string;
  founder: string;
  risks: number[];
  beats: string[];
  minAum: number;
  maxAum: number;
  minInvestors: number;
  minAgeYears: number;
  stopaj: "" | "0" | "17.5" | "bes";
  tefasStatus: "all" | "open" | "closed";
  participation: TriState;
  freeFund: TriState;
  foreign: TriState;
  indexFund: TriState;
  todayOnly: boolean;
}

export const DEFAULT_SCREENER_FILTERS: ScreenerFilterState = {
  scope: "YAT",
  category: "",
  founder: "",
  risks: [],
  beats: [],
  minAum: 0,
  maxAum: 0,
  minInvestors: 0,
  minAgeYears: 0,
  stopaj: "",
  tefasStatus: "all",
  participation: "any",
  freeFund: "any",
  foreign: "any",
  indexFund: "any",
  todayOnly: false,
};

export function countActiveFilters(f: ScreenerFilterState): number {
  let n = 0;
  if (f.category) n++;
  if (f.founder) n++;
  if (f.risks.length) n++;
  if (f.beats.length) n += f.beats.length;
  if (f.minAum > 0) n++;
  if (f.maxAum > 0) n++;
  if (f.minInvestors > 0) n++;
  if (f.minAgeYears > 0) n++;
  if (f.stopaj) n++;
  if (f.tefasStatus !== "all") n++;
  if (f.participation !== "any") n++;
  if (f.freeFund !== "any") n++;
  if (f.foreign !== "any") n++;
  if (f.indexFund !== "any") n++;
  if (f.todayOnly) n++;
  return n;
}

interface FilterPanelProps {
  filters: ScreenerFilterState;
  categories: CategoryCount[];
  founders: string[];
  benchmarkThresholds?: BenchmarkThresholds;
  todayCount?: number;
  onChange: (patch: Partial<ScreenerFilterState>) => void;
  onReset: () => void;
  onClose?: () => void;
}

/** Vertical filter controls shared by the docked desktop rail and mobile drawer. */
export function FilterPanelContent({
  filters,
  categories,
  founders,
  benchmarkThresholds,
  todayCount,
  onChange,
  onReset,
  onClose,
}: FilterPanelProps) {
  const toggleRisk = (r: number) => {
    const next = filters.risks.includes(r)
      ? filters.risks.filter((x) => x !== r)
      : [...filters.risks, r].sort((a, b) => a - b);
    onChange({ risks: next });
  };

  const toggleBeat = (key: string) => {
    const next = filters.beats.includes(key)
      ? filters.beats.filter((x) => x !== key)
      : [...filters.beats, key];
    onChange({ beats: next });
  };

  const activeCount = countActiveFilters(filters);

  const beatDefs: Array<{ key: string; label: string; pct?: number | null }> = [
    { key: "CPI_TR", label: "TÜFE", pct: benchmarkThresholds?.CPI_TR },
    { key: "GOLD_TRY", label: "Gram Altın", pct: benchmarkThresholds?.GOLD_TRY },
    { key: "USD_TRY", label: "USD/TRY", pct: benchmarkThresholds?.USD_TRY },
    { key: "BIST100", label: "BIST 100", pct: benchmarkThresholds?.BIST100 },
    { key: "CATEGORY", label: "Kategori Medyanı", pct: undefined },
  ];

  const TriSelect = ({
    label,
    value,
    onPick,
  }: {
    label: string;
    value: TriState;
    onPick: (v: TriState) => void;
  }) => (
    <div className="flex items-center justify-between gap-2 text-[11.5px]">
      <span className="text-[var(--fg-muted)]">{label}</span>
      <select
        className="input w-auto py-0.5 px-2 text-[11px]"
        value={value}
        onChange={(e) => onPick(e.target.value as TriState)}
      >
        <option value="any">Tümü</option>
        <option value="yes">Evet</option>
        <option value="no">Hayır</option>
      </select>
    </div>
  );

  return (
    <div className="text-xs divide-y divide-[var(--border)]">
      {/* Header */}
      <div className="px-4 py-3 flex items-center justify-between">
        <div className="font-semibold text-[var(--fg)] flex items-center gap-2">
          <span>Filtreler</span>
          {activeCount > 0 && (
            <span className="text-[10px] px-1.5 py-0 rounded bg-[var(--accent-soft)] text-[var(--accent)] font-semibold tabular-nums">
              {activeCount}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          {activeCount > 0 && (
            <button
              type="button"
              onClick={onReset}
              className="text-[11px] text-[var(--fg-muted)] hover:text-[var(--fg)] inline-flex items-center gap-1 cursor-pointer"
              title="Filtreleri sıfırla"
            >
              <RotateCcw className="w-3 h-3" />
              Sıfırla
            </button>
          )}
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className="p-1 rounded hover:bg-[var(--surface-subtle)] text-[var(--fg-muted)] cursor-pointer"
              aria-label="Kapat"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Category */}
      <div className="p-4 space-y-1">
        <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)] mb-2">
          Kategori
        </div>
        <button
          type="button"
          onClick={() => onChange({ category: "" })}
          className={cn(
            "w-full flex items-center justify-between px-2 py-1.5 rounded-md text-[11.5px] cursor-pointer transition-colors",
            !filters.category
              ? "bg-[var(--accent-soft)] text-[var(--accent)] font-semibold"
              : "text-[var(--fg-muted)] hover:bg-[var(--surface-subtle)] hover:text-[var(--fg)]"
          )}
        >
          <span>Tüm Kategoriler</span>
        </button>
        {categories.map((cat) => (
          <button
            key={cat.key}
            type="button"
            onClick={() => onChange({ category: filters.category === cat.key ? "" : cat.key })}
            className={cn(
              "w-full flex items-center justify-between gap-2 px-2 py-1.5 rounded-md text-[11.5px] cursor-pointer transition-colors tabular-nums",
              filters.category === cat.key
                ? "bg-[var(--accent-soft)] text-[var(--accent)] font-semibold"
                : "text-[var(--fg-muted)] hover:bg-[var(--surface-subtle)] hover:text-[var(--fg)]",
              cat.count === 0 && "opacity-40"
            )}
          >
            <span className="flex items-center gap-2 min-w-0">
              <span
                className="w-2 h-2 rounded-[2px] shrink-0"
                style={{ backgroundColor: cat.color }}
              />
              <span className="truncate">{cat.label}</span>
            </span>
            <span className="text-[10.5px] opacity-70">{cat.count}</span>
          </button>
        ))}
      </div>

      {/* Founder */}
      <div className="p-4 space-y-2">
        <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
          Yönetim Şirketi
        </div>
        <select
          className="input text-xs py-1.5"
          value={filters.founder}
          onChange={(e) => onChange({ founder: e.target.value })}
        >
          <option value="">Tümü ({founders.length})</option>
          {founders.map((f) => (
            <option key={f} value={f}>
              {f}
            </option>
          ))}
        </select>
      </div>

      {/* Benchmark outperform */}
      <div className="p-4 space-y-1.5">
        <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)] mb-1">
          Kıyas Üstü (1Y)
        </div>
        {beatDefs.map((b) => {
          const active = filters.beats.includes(b.key);
          const cnt = benchmarkThresholds?.counts?.[b.key];
          return (
            <label
              key={b.key}
              className="flex items-center justify-between gap-2 py-0.5 cursor-pointer text-[11.5px] tabular-nums"
            >
              <span className="flex items-center gap-2 min-w-0">
                <input
                  type="checkbox"
                  checked={active}
                  onChange={() => toggleBeat(b.key)}
                  className="accent-[var(--accent)] rounded"
                />
                <span className={active ? "text-[var(--fg)] font-medium" : "text-[var(--fg-muted)]"}>
                  {b.label}
                </span>
              </span>
              <span className="text-[10.5px] text-[var(--fg-subtle)] shrink-0">
                {b.pct !== undefined && b.pct !== null ? `${formatPct(b.pct)} · ` : ""}
                {cnt ?? ""}
              </span>
            </label>
          );
        })}
      </div>

      {/* Risk */}
      <div className="p-4 space-y-2">
        <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
          Risk Değeri (1–7)
        </div>
        <div className="grid grid-cols-7 gap-1">
          {[1, 2, 3, 4, 5, 6, 7].map((r) => (
            <button
              key={r}
              type="button"
              onClick={() => toggleRisk(r)}
              className={cn(
                "py-1 rounded border text-[11px] font-medium tabular-nums cursor-pointer transition-colors",
                filters.risks.includes(r)
                  ? "bg-[var(--accent)] text-white dark:text-[#0e1013] border-[var(--accent)] font-semibold"
                  : "border-[var(--border)] text-[var(--fg-muted)] hover:border-[var(--border-strong)] hover:text-[var(--fg)]"
              )}
            >
              {r}
            </button>
          ))}
        </div>
      </div>

      {/* Size / Investors / Age */}
      <div className="p-4 space-y-2.5">
        <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
          Ölçek & Vade
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div className="space-y-1">
            <div className="text-[10.5px] text-[var(--fg-subtle)]">Min. Büyüklük</div>
            <select
              className="input py-1 px-2 text-[11px]"
              value={filters.minAum}
              onChange={(e) => onChange({ minAum: Number(e.target.value) })}
            >
              <option value={0}>Sınırsız</option>
              <option value={10_000_000}>≥ 10 mn ₺</option>
              <option value={100_000_000}>≥ 100 mn ₺</option>
              <option value={1_000_000_000}>≥ 1 mlr ₺</option>
              <option value={10_000_000_000}>≥ 10 mlr ₺</option>
            </select>
          </div>
          <div className="space-y-1">
            <div className="text-[10.5px] text-[var(--fg-subtle)]">Maks. Büyüklük</div>
            <select
              className="input py-1 px-2 text-[11px]"
              value={filters.maxAum}
              onChange={(e) => onChange({ maxAum: Number(e.target.value) })}
            >
              <option value={0}>Sınırsız</option>
              <option value={100_000_000}>≤ 100 mn ₺</option>
              <option value={1_000_000_000}>≤ 1 mlr ₺</option>
              <option value={10_000_000_000}>≤ 10 mlr ₺</option>
            </select>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <div className="space-y-1">
            <div className="text-[10.5px] text-[var(--fg-subtle)]">Min. Yatırımcı</div>
            <select
              className="input py-1 px-2 text-[11px]"
              value={filters.minInvestors}
              onChange={(e) => onChange({ minInvestors: Number(e.target.value) })}
            >
              <option value={0}>Tümü</option>
              <option value={100}>≥ 100</option>
              <option value={1000}>≥ 1.000</option>
              <option value={10000}>≥ 10.000</option>
              <option value={100000}>≥ 100.000</option>
            </select>
          </div>
          <div className="space-y-1">
            <div className="text-[10.5px] text-[var(--fg-subtle)]">Fon Yaşı</div>
            <select
              className="input py-1 px-2 text-[11px]"
              value={filters.minAgeYears}
              onChange={(e) => onChange({ minAgeYears: Number(e.target.value) })}
            >
              <option value={0}>Tümü</option>
              <option value={1}>1+ yıl</option>
              <option value={3}>3+ yıl</option>
              <option value={5}>5+ yıl</option>
            </select>
          </div>
        </div>
      </div>

      {/* Tax & Traits */}
      <div className="p-4 space-y-2">
        <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
          Vergi & Özellikler
        </div>
        <div className="flex items-center justify-between gap-2 text-[11.5px]">
          <span className="text-[var(--fg-muted)]">Stopaj (tahmini)</span>
          <select
            className="input w-auto py-0.5 px-2 text-[11px]"
            value={filters.stopaj}
            onChange={(e) => onChange({ stopaj: e.target.value as ScreenerFilterState["stopaj"] })}
          >
            <option value="">Tümü</option>
            <option value="0">%0 (HSYF)</option>
            <option value="17.5">%17,5</option>
            <option value="bes">Stopajsız (BES)</option>
          </select>
        </div>
        <div className="flex items-center justify-between gap-2 text-[11.5px]">
          <span className="text-[var(--fg-muted)]">TEFAS durumu</span>
          <select
            className="input w-auto py-0.5 px-2 text-[11px]"
            value={filters.tefasStatus}
            onChange={(e) =>
              onChange({ tefasStatus: e.target.value as ScreenerFilterState["tefasStatus"] })
            }
          >
            <option value="all">Tümü</option>
            <option value="open">Açık</option>
            <option value="closed">Kapalı</option>
          </select>
        </div>
        <TriSelect
          label="Katılım"
          value={filters.participation}
          onPick={(v) => onChange({ participation: v })}
        />
        <TriSelect
          label="Serbest"
          value={filters.freeFund}
          onPick={(v) => onChange({ freeFund: v })}
        />
        <TriSelect
          label="Yabancı"
          value={filters.foreign}
          onPick={(v) => onChange({ foreign: v })}
        />
        <TriSelect
          label="Endeks"
          value={filters.indexFund}
          onPick={(v) => onChange({ indexFund: v })}
        />
        <label className="flex items-center gap-2 pt-1.5 cursor-pointer text-[11.5px] text-[var(--fg-muted)]">
          <input
            type="checkbox"
            checked={filters.todayOnly}
            onChange={(e) => onChange({ todayOnly: e.target.checked })}
            className="accent-[var(--accent)] rounded"
          />
          <span>
            Sadece güncel fiyatlılar
            {todayCount !== undefined ? ` (${todayCount})` : ""}
          </span>
        </label>
      </div>
    </div>
  );
}
