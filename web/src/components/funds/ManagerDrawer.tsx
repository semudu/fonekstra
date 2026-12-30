import { useEffect, useState } from "react";
import { Award, Briefcase, Building2, ExternalLink, Loader2, X } from "lucide-react";
import { api, type ManagerDetailResponse } from "../../lib/api";
import { cn, formatAumShort, formatDate, formatPct, pnlColorClass } from "../../lib/format";
import { FundAvatar } from "../ui/FundAvatar";
import { RiskBar } from "../ui/RiskBar";
import { ScoreBadge } from "../ui/ScoreBadge";

interface ManagerDrawerProps {
  managerName: string | null;
  onClose: () => void;
  onSelectFund: (fundCode: string) => void;
}

const CAT_COLORS = ["#38bdf8", "#2dd4bf", "#818cf8", "#a78bfa", "#fbbf24", "#fb7185"];

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "PY";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export function ManagerDrawer({ managerName, onClose, onSelectFund }: ManagerDrawerProps) {
  const [data, setData] = useState<ManagerDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!managerName) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onEsc);
    let alive = true;
    setLoading(true);
    setErr(null);
    setData(null);
    api
      .getManagerDetail(managerName)
      .then((res) => {
        if (alive) setData(res);
      })
      .catch((e) => {
        if (alive) setErr(e instanceof Error ? e.message : "Yönetici detayı yüklenemedi");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
      window.removeEventListener("keydown", onEsc);
    };
  }, [managerName, onClose]);

  if (!managerName) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/45 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl bg-[var(--surface)] h-full border-l border-[var(--border)] flex flex-col shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="p-5 border-b border-[var(--border)] flex items-start justify-between gap-3">
          <div className="flex items-start gap-3.5 min-w-0">
            <div
              className="w-11 h-11 rounded-2xl shrink-0 flex items-center justify-center font-display font-bold text-sm text-white shadow-md"
              style={{ background: "linear-gradient(135deg, #0d9488 0%, #4f46e5 100%)" }}
            >
              {initials(data?.name ?? managerName)}
            </div>
            <div className="min-w-0">
              <h2 className="font-display text-lg font-bold tracking-tight truncate">
                {data?.name ?? managerName}
              </h2>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--fg-muted)] mt-0.5">
                {data?.founders && data.founders.length > 0 && (
                  <span className="inline-flex items-center gap-1">
                    <Building2 className="w-3 h-3 text-[var(--accent)]" />
                    {data.founders.join(", ")}
                  </span>
                )}
                {data?.experience_years != null && (
                  <span className="inline-flex items-center gap-1">
                    <Briefcase className="w-3 h-3 text-sky-400" />
                    {data.experience_years} yıl deneyim
                  </span>
                )}
              </div>
            </div>
          </div>
          <button type="button" onClick={onClose} className="btn-ghost p-1.5" aria-label="Kapat">
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {loading && (
            <div className="py-16 flex flex-col items-center gap-2 text-xs text-[var(--fg-muted)]">
              <Loader2 className="w-5 h-5 animate-spin text-[var(--accent)]" />
              <span>Yönetici karnesi hazırlanıyor…</span>
            </div>
          )}

          {err && (
            <div className="p-4 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-[var(--negative)]">
              {err}
            </div>
          )}

          {data && (
            <>
              {/* 4 KPI cards */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums">
                <div className="p-3.5 rounded-xl bg-[var(--surface-subtle)]/80 border border-[var(--border)]">
                  <div className="text-[10.5px] text-[var(--fg-muted)]">Yönettiği Fon</div>
                  <div className="font-display text-xl font-bold mt-0.5">{data.active_fund_count}</div>
                </div>
                <div className="p-3.5 rounded-xl bg-[var(--surface-subtle)]/80 border border-[var(--border)]">
                  <div className="text-[10.5px] text-[var(--fg-muted)]">Toplam Büyüklük</div>
                  <div className="font-display text-lg font-bold mt-0.5">
                    {formatAumShort(data.total_aum_tl)}
                  </div>
                </div>
                <div className="p-3.5 rounded-xl bg-[var(--surface-subtle)]/80 border border-[var(--border)]">
                  <div className="text-[10.5px] text-[var(--fg-muted)]">Ağırlıklı 1Y Getiri</div>
                  <div
                    className={cn(
                      "font-display text-xl font-bold mt-0.5",
                      pnlColorClass(data.aum_weighted_ret_1y)
                    )}
                  >
                    {formatPct(data.aum_weighted_ret_1y)}
                  </div>
                </div>
                <div className="p-3.5 rounded-xl bg-[var(--surface-subtle)]/80 border border-[var(--border)]">
                  <div className="text-[10.5px] text-[var(--fg-muted)]">Ort. Skor</div>
                  <div className="mt-1">
                    <ScoreBadge score={data.avg_score} />
                  </div>
                </div>
              </div>

              {/* Licenses & Career */}
              {(data.licenses.length > 0 || data.recent_roles) && (
                <div className="p-4 rounded-2xl border border-[var(--border)] bg-[var(--surface-subtle)]/40 space-y-3">
                  {data.licenses.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)] flex items-center gap-1.5">
                        <Award className="w-3.5 h-3.5 text-amber-400" />
                        Lisanslar
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {data.licenses.map((lic, i) => (
                          <span
                            key={i}
                            className="text-[11px] px-2.5 py-0.5 rounded-full bg-amber-500/12 border border-amber-500/25 text-amber-700 dark:text-amber-300 font-medium"
                          >
                            {lic}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                  {data.recent_roles && (
                    <div className="space-y-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
                        Kariyer Özeti
                      </div>
                      <p className="text-xs text-[var(--fg-muted)] leading-relaxed">
                        {data.recent_roles}
                      </p>
                    </div>
                  )}
                </div>
              )}

              {/* Category Breakdown */}
              {data.category_breakdown.length > 0 && (
                <div className="space-y-2">
                  <div className="text-xs font-semibold">Kategori Odak Dağılımı</div>
                  <div className="h-2.5 w-full rounded-full overflow-hidden flex gap-[2px] bg-[var(--surface-subtle)]">
                    {data.category_breakdown.map((c, idx) => (
                      <div
                        key={c.category_label}
                        className="h-full first:rounded-l-full last:rounded-r-full"
                        style={{
                          width: `${Math.max(2, c.share_pct)}%`,
                          backgroundColor: CAT_COLORS[idx % CAT_COLORS.length],
                        }}
                        title={`${c.category_label}: %${c.share_pct.toFixed(1)}`}
                      />
                    ))}
                  </div>
                  <div className="flex flex-wrap gap-3 text-[11px] text-[var(--fg-muted)] tabular-nums">
                    {data.category_breakdown.map((c, idx) => (
                      <span key={c.category_label} className="inline-flex items-center gap-1.5">
                        <span
                          className="w-2 h-2 rounded-full"
                          style={{ backgroundColor: CAT_COLORS[idx % CAT_COLORS.length] }}
                        />
                        {c.category_label} · {c.fund_count} fon ({formatPct(c.share_pct, false)})
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {/* Managed Funds Table */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--fg-muted)]">
                    Yönettiği Fonlar ({data.funds.length})
                  </h3>
                  {data.total_investors > 0 && (
                    <span className="text-[11px] text-[var(--fg-subtle)] tabular-nums">
                      Toplam {data.total_investors.toLocaleString("tr-TR")} yatırımcı
                    </span>
                  )}
                </div>
                <div className="border border-[var(--border)] rounded-2xl overflow-x-auto">
                  <table className="w-full text-xs tabular-nums">
                    <thead className="bg-[var(--surface-subtle)]/70 text-[var(--fg-subtle)] text-[10.5px] uppercase tracking-wider">
                      <tr>
                        <th className="text-left px-3.5 py-2.5 font-medium">Fon</th>
                        <th className="text-right px-2.5 py-2.5 font-medium">Atanma</th>
                        <th className="text-right px-2.5 py-2.5 font-medium">Büyüklük</th>
                        <th className="text-right px-2.5 py-2.5 font-medium">1Y</th>
                        <th className="text-center px-2.5 py-2.5 font-medium">Risk</th>
                        <th className="text-center px-3 py-2.5 font-medium">Skor</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)]">
                      {data.funds.map((f) => (
                        <tr
                          key={f.fund_code}
                          onClick={() => {
                            onSelectFund(f.fund_code);
                            onClose();
                          }}
                          className="hover:bg-[var(--surface-hover)] cursor-pointer transition-colors"
                        >
                          <td className="px-3.5 py-2.5 min-w-[200px]">
                            <div className="flex items-center gap-2.5">
                              <FundAvatar code={f.fund_code} category={f.category} size="sm" />
                              <div className="min-w-0">
                                <div className="flex items-center gap-1.5">
                                  <span className="font-mono font-semibold">{f.fund_code}</span>
                                  <ExternalLink className="w-2.5 h-2.5 text-[var(--fg-subtle)]" />
                                </div>
                                <div className="text-[10.5px] text-[var(--fg-muted)] truncate max-w-[210px]">
                                  {f.title}
                                </div>
                              </div>
                            </div>
                          </td>
                          <td className="px-2.5 py-2.5 text-right text-[var(--fg-subtle)] whitespace-nowrap">
                            {formatDate(f.appointed_date)}
                          </td>
                          <td className="px-2.5 py-2.5 text-right whitespace-nowrap">
                            {formatAumShort(f.portfolio_size)}
                          </td>
                          <td
                            className={cn(
                              "px-2.5 py-2.5 text-right font-semibold whitespace-nowrap",
                              pnlColorClass(f.ret_1y)
                            )}
                          >
                            {formatPct(f.ret_1y)}
                          </td>
                          <td className="px-2.5 py-2.5 text-center">
                            <RiskBar value={f.risk_value} compact />
                          </td>
                          <td className="px-3 py-2.5 text-center">
                            <ScoreBadge score={f.score} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
