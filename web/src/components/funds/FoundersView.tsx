import { useEffect, useMemo, useState } from "react";
import { ArrowRight, Search } from "lucide-react";
import { api, type FounderSummary } from "../../lib/api";
import { cn, formatAumShort, formatPct, pnlColorClass } from "../../lib/format";

interface FoundersViewProps {
  onSelectFund: (code: string) => void;
  onBrowseFounder: (founder: string) => void;
}

export function FoundersView({ onSelectFund, onBrowseFounder }: FoundersViewProps) {
  const [fundType, setFundType] = useState("ALL");
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<FounderSummary[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api
      .getFounders(fundType === "ALL" ? undefined : fundType)
      .then((res) => {
        if (alive) setItems(res.items);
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
  }, [fundType]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter((f) => f.founder.toLowerCase().includes(q));
  }, [items, query]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">Yönetim Şirketleri</h2>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5 tabular-nums">
            {filtered.length} kurucu şirket · Toplam yönetilen büyüklüğe göre sıralı
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-[220px]">
            <Search className="w-3.5 h-3.5 text-[var(--fg-subtle)] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              className="input pl-8 rounded-full py-1.5 text-xs"
              placeholder="Kurucu ara…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <div className="inline-flex rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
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
                className={cn(
                  "px-2.5 py-1 rounded-full cursor-pointer",
                  fundType === k
                    ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs font-semibold"
                    : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
                )}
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
                <th className="text-left px-4 py-2.5 font-medium">Kurucu / PYŞ</th>
                <th className="text-right px-3 py-2.5 font-medium">Fon Sayısı</th>
                <th className="text-right px-3 py-2.5 font-medium">Toplam Büyüklük</th>
                <th className="text-right px-3 py-2.5 font-medium">Yatırımcı</th>
                <th className="text-right px-3 py-2.5 font-medium">Ort. 1A</th>
                <th className="text-right px-3 py-2.5 font-medium">Ort. 1Y</th>
                <th className="text-left px-3 py-2.5 font-medium">Öne Çıkan Fonlar</th>
                <th className="w-[120px]" />
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)] tabular-nums">
              {loading ? (
                <tr>
                  <td colSpan={8} className="px-5 py-12 text-center text-xs text-[var(--fg-muted)]">
                    Kurucular yükleniyor…
                  </td>
                </tr>
              ) : (
                filtered.map((f) => (
                  <tr
                    key={f.founder}
                    className="hover:bg-[var(--surface-subtle)]/60 transition-colors"
                  >
                    <td className="px-4 py-3 font-semibold text-[var(--fg)] whitespace-nowrap">
                      {f.founder}
                    </td>
                    <td className="px-3 py-3 text-right">{f.fund_count}</td>
                    <td className="px-3 py-3 text-right font-semibold whitespace-nowrap">
                      {formatAumShort(f.total_aum_tl)}
                    </td>
                    <td className="px-3 py-3 text-right text-[var(--fg-muted)]">
                      {f.total_investors.toLocaleString("tr-TR")}
                    </td>
                    <td className={cn("px-3 py-3 text-right font-medium", pnlColorClass(f.avg_ret_1m))}>
                      {formatPct(f.avg_ret_1m)}
                    </td>
                    <td className={cn("px-3 py-3 text-right font-semibold", pnlColorClass(f.avg_ret_1y))}>
                      {formatPct(f.avg_ret_1y)}
                    </td>
                    <td className="px-3 py-3">
                      <div className="flex flex-wrap gap-1">
                        {f.top_funds.map((tf) => (
                          <button
                            key={tf.fund_code}
                            type="button"
                            onClick={() => onSelectFund(tf.fund_code)}
                            title={tf.title}
                            className="px-1.5 py-0.5 rounded bg-[var(--surface-subtle)] border border-[var(--border)] font-mono text-[10.5px] font-semibold hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                          >
                            {tf.fund_code}
                          </button>
                        ))}
                      </div>
                    </td>
                    <td className="px-3 py-3 text-right whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => onBrowseFounder(f.founder)}
                        className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
                      >
                        Listele
                        <ArrowRight className="w-3 h-3" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
