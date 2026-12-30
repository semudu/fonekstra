import { useEffect, useState } from "react";
import { ArrowUpDown, Award, Briefcase, Loader2, Search, Users } from "lucide-react";
import { api, type PortfolioManagerSummary } from "../../lib/api";
import { cn, formatAumShort, formatPct, pnlColorClass } from "../../lib/format";
import { ScoreBadge } from "../ui/ScoreBadge";
import { ManagerDrawer } from "./ManagerDrawer";

interface ManagersViewProps {
  onSelectFund: (fundCode: string) => void;
}

type SortKey = "total_aum_tl" | "avg_score" | "aum_weighted_ret_1y" | "fund_count" | "total_investors";

const SORT_LABELS: Record<SortKey, string> = {
  total_aum_tl: "Toplam Büyüklük",
  avg_score: "Ort. Skor",
  aum_weighted_ret_1y: "Ağırlıklı 1Y Getiri",
  fund_count: "Fon Sayısı",
  total_investors: "Yatırımcı Sayısı",
};

export function ManagersView({ onSelectFund }: ManagersViewProps) {
  const [query, setQuery] = useState("");
  const [sortBy, setSortBy] = useState<SortKey>("total_aum_tl");
  const [items, setItems] = useState<PortfolioManagerSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [profiledFunds, setProfiledFunds] = useState(0);
  const [loading, setLoading] = useState(true);
  const [activeManager, setActiveManager] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    const timer = window.setTimeout(() => {
      api
        .listManagers({ q: query, sort_by: sortBy, sort_desc: true, limit: 150 })
        .then((res) => {
          if (!alive) return;
          setItems(res.items);
          setTotal(res.total_managers);
          setProfiledFunds(res.profiled_funds_count);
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
      window.clearTimeout(timer);
    };
  }, [query, sortBy]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5 flex-1 min-w-[240px]">
          <div className="relative flex-1 max-w-sm">
            <Search className="w-3.5 h-3.5 text-[var(--fg-subtle)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              className="input pl-9"
              placeholder="Yönetici, kurucu veya fon kodu ara…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <div className="inline-flex items-center gap-1.5 text-xs text-[var(--fg-muted)]">
            <ArrowUpDown className="w-3.5 h-3.5" />
            <div className="seg-group">
              {(Object.keys(SORT_LABELS) as SortKey[]).map((k) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setSortBy(k)}
                  className={cn("seg-btn px-2 py-1 text-[11px]", sortBy === k && "seg-btn-active")}
                >
                  {SORT_LABELS[k]}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="text-[11.5px] text-[var(--fg-muted)] tabular-nums">
          <b className="text-[var(--fg)]">{total}</b> yönetici ·{" "}
          <b className="text-[var(--fg)]">{profiledFunds}</b> profillenmiş fondan
        </div>
      </div>

      {loading && items.length === 0 ? (
        <div className="card p-12 flex items-center justify-center gap-2 text-xs text-[var(--fg-muted)]">
          <Loader2 className="w-4 h-4 animate-spin text-[var(--accent)]" />
          <span>Yöneticiler yükleniyor…</span>
        </div>
      ) : items.length === 0 ? (
        <div className="card p-10 text-center space-y-2">
          <Users className="w-7 h-7 mx-auto text-[var(--fg-subtle)]" />
          <div className="text-sm font-semibold">Henüz eşleşen yönetici kaydı yok</div>
          <p className="text-xs text-[var(--fg-muted)] max-w-md mx-auto">
            Yönetici bilgileri KAP fon profillerinden otomatik derlenir. Bir fonun detay sayfasını
            açtığında veya arka plan profil zenginleştirmesi ilerledikçe bu liste otomatik büyür.
          </p>
        </div>
      ) : (
        <div className="card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-[12.5px] tabular-nums">
              <thead className="bg-[var(--surface-subtle)]/60 text-[var(--fg-subtle)] text-[10.5px] uppercase tracking-wider border-b border-[var(--border)]">
                <tr>
                  <th className="text-left px-5 py-3 font-medium">Portföy Yöneticisi</th>
                  <th className="text-left px-3 py-3 font-medium">Kurucu(lar)</th>
                  <th className="text-center px-3 py-3 font-medium">Fon</th>
                  <th className="text-right px-3 py-3 font-medium">Büyüklük</th>
                  <th className="text-right px-3 py-3 font-medium">Ağırlıklı 1Y</th>
                  <th className="text-center px-3 py-3 font-medium">Ort. Skor</th>
                  <th className="text-left px-5 py-3 font-medium">Öne Çıkan Fonlar</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {items.map((mgr) => (
                  <tr
                    key={mgr.key}
                    onClick={() => setActiveManager(mgr.name)}
                    className="hover:bg-[var(--surface-hover)] cursor-pointer transition-colors"
                  >
                    <td className="px-5 py-3.5 min-w-[200px]">
                      <div className="font-semibold text-[var(--fg)]">{mgr.name}</div>
                      <div className="flex flex-wrap items-center gap-2 text-[10.5px] text-[var(--fg-subtle)] mt-0.5">
                        {mgr.experience_years != null && (
                          <span className="inline-flex items-center gap-1">
                            <Briefcase className="w-2.5 h-2.5" />
                            {mgr.experience_years} yıl
                          </span>
                        )}
                        {mgr.licenses.length > 0 && (
                          <span className="inline-flex items-center gap-1">
                            <Award className="w-2.5 h-2.5 text-amber-400" />
                            {mgr.licenses.length} lisans
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="px-3 py-3.5 text-xs text-[var(--fg-muted)] max-w-[180px] truncate">
                      {mgr.founders.join(", ") || "—"}
                    </td>
                    <td className="px-3 py-3.5 text-center font-semibold">{mgr.active_fund_count}</td>
                    <td className="px-3 py-3.5 text-right font-medium whitespace-nowrap">
                      {formatAumShort(mgr.total_aum_tl)}
                    </td>
                    <td
                      className={cn(
                        "px-3 py-3.5 text-right font-semibold whitespace-nowrap",
                        pnlColorClass(mgr.aum_weighted_ret_1y)
                      )}
                    >
                      {formatPct(mgr.aum_weighted_ret_1y)}
                    </td>
                    <td className="px-3 py-3.5 text-center">
                      <ScoreBadge score={mgr.avg_score} />
                    </td>
                    <td className="px-5 py-3.5">
                      <div className="flex flex-wrap gap-1.5">
                        {mgr.top_funds.map((tf) => (
                          <button
                            key={tf.fund_code}
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectFund(tf.fund_code);
                            }}
                            className="px-2 py-0.5 rounded-md border border-[var(--border)] bg-[var(--surface-subtle)] hover:border-[var(--accent)] hover:text-[var(--accent)] font-mono text-[10.5px] font-semibold cursor-pointer transition-colors"
                          >
                            {tf.fund_code}
                          </button>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="text-[11px] text-[var(--fg-subtle)] px-1">
        Not: Liste şu ana kadar KAP profili indirilen {profiledFunds} fonun verilerinden oluşturulur.
        Herhangi bir yöneticiye tıklayarak tüm fonlarını ve kariyer özetini görebilirsin.
      </div>

      <ManagerDrawer
        managerName={activeManager}
        onClose={() => setActiveManager(null)}
        onSelectFund={onSelectFund}
      />
    </div>
  );
}
