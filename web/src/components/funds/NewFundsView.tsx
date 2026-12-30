import { useEffect, useState } from "react";
import { Check, Plus, Star } from "lucide-react";
import { api, type NewFundItem } from "../../lib/api";
import { cn, formatAumShort, formatDate, formatPct, pnlColorClass } from "../../lib/format";
import { FundAvatar } from "../ui/FundAvatar";
import { RiskBar } from "../ui/RiskBar";
import { Sparkline } from "../ui/Sparkline";

interface NewFundsViewProps {
  onSelectFund: (code: string) => void;
  watchlistCodes: Set<string>;
  onToggleWatchlist: (code: string) => void;
  compareCodes: string[];
  onToggleCompare: (code: string) => void;
}

const DAY_OPTIONS = [
  { value: 30, label: "Son 30 gün" },
  { value: 90, label: "Son 90 gün" },
  { value: 180, label: "Son 180 gün" },
  { value: 365, label: "Son 1 yıl" },
] as const;

export function NewFundsView({
  onSelectFund,
  watchlistCodes,
  onToggleWatchlist,
  compareCodes,
  onToggleCompare,
}: NewFundsViewProps) {
  const [days, setDays] = useState(90);
  const [fundType, setFundType] = useState("ALL");
  const [items, setItems] = useState<NewFundItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api
      .getNewFunds(days, fundType === "ALL" ? undefined : fundType, 60)
      .then((res) => {
        if (!alive) return;
        setItems(res.items);
        setTotal(res.total);
      })
      .catch(() => {
        if (alive) setItems([]);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [days, fundType]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">Yeni Açılan Fonlar</h2>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5 tabular-nums">
            Son {days} gün içinde TEFAS/BEFAS&apos;ta ilk kez fiyatlanan {total} yeni fon (geçmiş
            veri tabanına düşen eski fonlar otomatik filtrelenir)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="seg-group">
            {DAY_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                onClick={() => setDays(opt.value)}
                className={cn("seg-btn", days === opt.value && "seg-btn-active")}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="seg-group">
            {(
              [
                ["ALL", "Hepsi"],
                ["YAT", "YAT"],
                ["EMK", "BES"],
                ["BYF", "BYF"],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setFundType(k)}
                className={cn("seg-btn", fundType === k && "seg-btn-active")}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-[12.5px]">
            <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] text-[10.5px] uppercase tracking-wide">
              <tr>
                <th className="text-left px-4 py-2.5 font-medium">Fon</th>
                <th className="text-left px-3 py-2.5 font-medium">İlk Fiyat</th>
                <th className="text-center px-2 py-2.5 font-medium">Grafik</th>
                <th className="text-right px-3 py-2.5 font-medium">Fiyat</th>
                <th className="text-right px-3 py-2.5 font-medium">Açılıştan Beri</th>
                <th className="text-right px-3 py-2.5 font-medium">Büyüklük</th>
                <th className="text-right px-3 py-2.5 font-medium">Yatırımcı</th>
                <th className="text-right px-3 py-2.5 font-medium">Risk</th>
                <th className="w-[68px]" />
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)] tabular-nums">
              {loading ? (
                <tr>
                  <td colSpan={9} className="px-5 py-12 text-center text-xs text-[var(--fg-muted)]">
                    Yeni fonlar taranıyor…
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-5 py-12 text-center text-xs text-[var(--fg-muted)]">
                    Seçili aralıkta yeni fon bulunamadı.
                  </td>
                </tr>
              ) : (
                items.map((f) => {
                  const starred = watchlistCodes.has(f.fund_code);
                  const compared = compareCodes.includes(f.fund_code);
                  return (
                    <tr
                      key={f.fund_code}
                      onClick={() => onSelectFund(f.fund_code)}
                      className="hover:bg-[var(--surface-subtle)]/70 transition-colors cursor-pointer"
                    >
                      <td className="px-4 py-2.5 min-w-[230px]">
                        <div className="flex items-center gap-2.5">
                          <FundAvatar code={f.fund_code} category={f.category} />
                          <div className="min-w-0">
                            <div className="text-[12.5px] font-medium truncate max-w-[260px]">
                              {f.title}
                            </div>
                            <div className="flex items-center gap-1.5 text-[10.5px] text-[var(--fg-muted)] mt-0.5">
                              <span className="font-mono font-semibold text-[var(--fg)]">
                                {f.fund_code}
                              </span>
                              <span>{f.category_label}</span>
                              {f.founder && <span className="truncate opacity-75">· {f.founder}</span>}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap">
                        <div className="text-xs font-medium">{formatDate(f.first_date)}</div>
                        <div className="text-[10.5px] text-[var(--accent)] font-medium">
                          {f.days_since_launch === 0 ? "Bugün" : `${f.days_since_launch} gün önce`}
                        </div>
                      </td>
                      <td className="px-2 py-2 text-center">
                        <div className="inline-flex">
                          <Sparkline values={f.sparkline_1y} width={76} height={24} />
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right whitespace-nowrap">
                        {f.latest_price !== null ? `${f.latest_price.toFixed(4)} ₺` : "—"}
                      </td>
                      <td
                        className={cn(
                          "px-3 py-2.5 text-right font-semibold",
                          pnlColorClass(f.ret_since_launch)
                        )}
                      >
                        {formatPct(f.ret_since_launch)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-medium whitespace-nowrap">
                        {formatAumShort(f.portfolio_size)}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        {f.person_count !== null ? f.person_count.toLocaleString("tr-TR") : "—"}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <div className="inline-flex justify-end">
                          <RiskBar value={f.risk_value} source={f.risk_source} compact />
                        </div>
                      </td>
                      <td
                        className="px-2.5 py-2.5 text-right whitespace-nowrap"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="inline-flex items-center gap-0.5">
                          <button
                            type="button"
                            onClick={() => onToggleWatchlist(f.fund_code)}
                            className={cn(
                              "p-1.5 rounded-lg cursor-pointer",
                              starred
                                ? "text-amber-400"
                                : "text-[var(--fg-subtle)] hover:text-[var(--fg)]"
                            )}
                          >
                            <Star className={cn("w-3.5 h-3.5", starred && "fill-amber-400")} />
                          </button>
                          <button
                            type="button"
                            onClick={() => onToggleCompare(f.fund_code)}
                            className={cn(
                              "p-1.5 rounded-lg cursor-pointer",
                              compared
                                ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                                : "text-[var(--fg-subtle)] hover:text-[var(--fg)]"
                            )}
                          >
                            {compared ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
