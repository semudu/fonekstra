import { useEffect, useState } from "react";
import { ArrowUpDown, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { api, type ScreenerFund } from "../lib/api";
import { cn, formatPct, formatTLCompact, pnlColorClass } from "../lib/format";

interface FundsPageProps {
  onSelectFund: (fundCode: string) => void;
}

type SortKey =
  | "portfolio_size"
  | "person_count"
  | "latest_price"
  | "ret_1m"
  | "ret_3m"
  | "ret_ytd"
  | "ret_1y"
  | "ret_3y"
  | "max_drawdown_1y"
  | "volatility_1y"
  | "management_fee_annual";

const PAGE_SIZE = 50;

export function FundsPage({ onSelectFund }: FundsPageProps) {
  const [query, setQuery] = useState("");
  const [fundType, setFundType] = useState<string>("ALL");
  const [founder, setFounder] = useState<string>("");
  const [sortBy, setSortBy] = useState<SortKey>("portfolio_size");
  const [sortDesc, setSortDesc] = useState(true);
  const [page, setPage] = useState(0);

  const [items, setItems] = useState<ScreenerFund[]>([]);
  const [total, setTotal] = useState(0);
  const [founders, setFounders] = useState<string[]>([]);
  const [fundTypes, setFundTypes] = useState<string[]>(["YAT"]);
  const [asOfDate, setAsOfDate] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    setPage(0);
  }, [query, fundType, founder, sortBy, sortDesc]);

  useEffect(() => {
    let alive = true;
    const t = window.setTimeout(() => {
      setLoading(true);
      api
        .screenFunds({
          q: query.trim() || undefined,
          fund_type: fundType === "ALL" ? undefined : fundType,
          founder: founder || undefined,
          sort_by: sortBy,
          sort_desc: sortDesc,
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
        })
        .then((res) => {
          if (!alive) return;
          setItems(res.items);
          setTotal(res.total);
          if (res.founders.length) setFounders(res.founders);
          if (res.fund_types.length) setFundTypes(res.fund_types);
          setAsOfDate(res.as_of_date);
        })
        .catch(() => {
          if (alive) setItems([]);
        })
        .finally(() => {
          if (alive) setLoading(false);
        });
    }, 180);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [query, fundType, founder, sortBy, sortDesc, page]);

  const toggleSort = (col: SortKey) => {
    if (sortBy === col) setSortDesc((d) => !d);
    else {
      setSortBy(col);
      setSortDesc(true);
    }
  };

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const Th = ({ col, label, right = true }: { col: SortKey; label: string; right?: boolean }) => (
    <th className={cn("px-3 py-3 font-medium whitespace-nowrap", right ? "text-right" : "text-left")}>
      <button
        type="button"
        onClick={() => toggleSort(col)}
        className={cn(
          "inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]",
          sortBy === col && "text-[var(--accent)] font-semibold"
        )}
      >
        {label}
        <ArrowUpDown className="w-3 h-3" />
      </button>
    </th>
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Fon Tarayıcı</h1>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            {total.toLocaleString("tr-TR")} fon · Veri tarihi: {asOfDate ?? "—"} · Detaylı grafik
            ve X-Ray için herhangi bir fona tıkla
          </p>
        </div>
      </div>

      {/* Filters */}
      <div className="card p-4 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-4 h-4 text-[var(--fg-subtle)] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            className="input pl-9"
            placeholder="Fon kodu, adı veya kurucu ara (örn. AFT, teknoloji, Ak Portföy)…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>

        <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
          {["ALL", ...fundTypes].map((ft) => (
            <button
              key={ft}
              type="button"
              onClick={() => setFundType(ft)}
              className={cn(
                "px-2.5 py-1 rounded-md cursor-pointer",
                fundType === ft
                  ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs"
                  : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
              )}
            >
              {ft === "ALL" ? "Tümü" : ft}
            </button>
          ))}
        </div>

        {founders.length > 0 && (
          <select
            className="input w-auto max-w-[220px] text-xs"
            value={founder}
            onChange={(e) => setFounder(e.target.value)}
          >
            <option value="">Tüm Kurucular</option>
            {founders.map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
        )}
      </div>

      {/* Table */}
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-[12.5px]">
            <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] text-[10.5px] uppercase tracking-wide">
              <tr>
                <th className="text-left px-4 py-3 font-medium">Fon</th>
                <Th col="latest_price" label="Fiyat" />
                <Th col="ret_1m" label="1A" />
                <Th col="ret_3m" label="3A" />
                <Th col="ret_ytd" label="YTD" />
                <Th col="ret_1y" label="1Y" />
                <Th col="ret_3y" label="3Y" />
                <Th col="max_drawdown_1y" label="Max DD" />
                <Th col="volatility_1y" label="Vol." />
                <Th col="portfolio_size" label="Büyüklük" />
                <Th col="person_count" label="Yatırımcı" />
                <Th col="management_fee_annual" label="Ücret" />
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)] tabular-nums">
              {loading && items.length === 0 ? (
                <tr>
                  <td colSpan={12} className="px-5 py-12 text-center text-xs text-[var(--fg-muted)]">
                    Fon metrikleri hesaplanıyor…
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={12} className="px-5 py-12 text-center text-xs text-[var(--fg-muted)]">
                    Filtrelere uyan fon bulunamadı.
                  </td>
                </tr>
              ) : (
                items.map((f) => (
                  <tr
                    key={f.fund_code}
                    onClick={() => onSelectFund(f.fund_code)}
                    className="hover:bg-[var(--surface-subtle)]/70 transition-colors cursor-pointer"
                  >
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-1.5">
                        <span className="font-semibold text-[var(--fg)]">{f.fund_code}</span>
                        {f.is_equity_intensive && (
                          <span className="text-[9.5px] px-1.5 py-0.2 rounded bg-emerald-500/12 text-[var(--positive)] font-medium">
                            %0
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-[var(--fg-muted)] max-w-[230px] truncate">
                        {f.title}
                      </div>
                    </td>
                    <td className="px-3 py-3 text-right text-[var(--fg-muted)]">
                      {f.latest_price !== null ? f.latest_price.toFixed(4) : "—"}
                    </td>
                    <td className={cn("px-3 py-3 text-right font-medium", pnlColorClass(f.ret_1m))}>
                      {formatPct(f.ret_1m)}
                    </td>
                    <td className={cn("px-3 py-3 text-right font-medium", pnlColorClass(f.ret_3m))}>
                      {formatPct(f.ret_3m)}
                    </td>
                    <td className={cn("px-3 py-3 text-right font-medium", pnlColorClass(f.ret_ytd))}>
                      {formatPct(f.ret_ytd)}
                    </td>
                    <td className={cn("px-3 py-3 text-right font-semibold", pnlColorClass(f.ret_1y))}>
                      {formatPct(f.ret_1y)}
                    </td>
                    <td className={cn("px-3 py-3 text-right font-medium", pnlColorClass(f.ret_3y))}>
                      {formatPct(f.ret_3y)}
                    </td>
                    <td className="px-3 py-3 text-right text-[var(--negative)]">
                      {formatPct(f.max_drawdown_1y)}
                    </td>
                    <td className="px-3 py-3 text-right text-[var(--fg-muted)]">
                      {formatPct(f.volatility_1y, false)}
                    </td>
                    <td className="px-3 py-3 text-right font-medium whitespace-nowrap">
                      {formatTLCompact(f.portfolio_size)}
                    </td>
                    <td className="px-3 py-3 text-right text-[var(--fg-muted)]">
                      {f.person_count !== null ? f.person_count.toLocaleString("tr-TR") : "—"}
                    </td>
                    <td className="px-3 py-3 text-right text-[var(--fg-muted)]">
                      {f.management_fee_annual !== null
                        ? formatPct(f.management_fee_annual, false)
                        : "—"}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination */}
        <div className="px-4 py-3 border-t border-[var(--border)] flex items-center justify-between text-xs text-[var(--fg-muted)]">
          <span className="tabular-nums">
            Sayfa {page + 1} / {totalPages} ({total.toLocaleString("tr-TR")} fon)
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              className="btn-ghost py-1 px-2 text-xs"
            >
              <ChevronLeft className="w-3.5 h-3.5" />
              Önceki
            </button>
            <button
              type="button"
              disabled={page + 1 >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="btn-ghost py-1 px-2 text-xs"
            >
              Sonraki
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
