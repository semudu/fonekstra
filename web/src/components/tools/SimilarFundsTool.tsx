import { useEffect, useState } from "react";
import { Dna, GitCompareArrows } from "lucide-react";
import { api, type SimilarFundItem, type SimilarFundsResponse } from "../../lib/api";
import { cn, formatAumShort, formatPct, pnlColorClass } from "../../lib/format";
import { FundAvatar } from "../ui/FundAvatar";
import { RiskBar } from "../ui/RiskBar";
import { FundPickerInput } from "./FundPickerInput";

interface SimilarFundsToolProps {
  onSelectFund: (code: string) => void;
  onComparePair: (codeA: string, codeB: string) => void;
}

export function SimilarFundsTool({ onSelectFund, onComparePair }: SimilarFundsToolProps) {
  const [fundCode, setFundCode] = useState("AFT");
  const [days, setDays] = useState(365);
  const [data, setData] = useState<SimilarFundsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const code = fundCode.trim().toUpperCase();
    if (!code) return;
    let alive = true;
    setLoading(true);
    setErr(null);
    api
      .findSimilarFunds(code, days, 10)
      .then((res) => {
        if (alive) setData(res);
      })
      .catch((e) => {
        if (alive) {
          setErr(e instanceof Error ? e.message : "Korelasyon hesaplanamadı");
          setData(null);
        }
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [fundCode, days]);

  const renderTable = (title: string, subtitle: string, rows: SimilarFundItem[], tone: "sim" | "div") => (
    <div className="card overflow-hidden">
      <div className="px-4 py-3.5 border-b border-[var(--border)]">
        <h3 className="text-sm font-semibold">{title}</h3>
        <p className="text-[11px] text-[var(--fg-muted)]">{subtitle}</p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-[12px] tabular-nums">
          <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] text-[10.5px] uppercase tracking-wide">
            <tr>
              <th className="text-left px-3.5 py-2.5">Fon</th>
              <th className="text-right px-2.5 py-2.5">Korelasyon</th>
              <th className="text-right px-2.5 py-2.5">1Y</th>
              <th className="text-right px-2.5 py-2.5">Risk</th>
              <th className="text-right px-2.5 py-2.5">Büyüklük</th>
              <th className="w-[40px]" />
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border)]">
            {rows.map((r) => (
              <tr
                key={r.fund_code}
                onClick={() => onSelectFund(r.fund_code)}
                className="hover:bg-[var(--surface-subtle)]/70 cursor-pointer"
              >
                <td className="px-3.5 py-2.5">
                  <div className="flex items-center gap-2">
                    <FundAvatar code={r.fund_code} category={r.category} size="sm" />
                    <div className="min-w-0">
                      <div className="font-mono font-semibold text-xs flex items-center gap-1.5">
                        {r.fund_code}
                        {r.holdings_overlap_pct !== null && (
                          <span className="text-[9.5px] px-1 rounded bg-amber-500/15 text-amber-600 dark:text-amber-300 font-sans">
                            X-Ray %{r.holdings_overlap_pct.toFixed(0)}
                          </span>
                        )}
                      </div>
                      <div className="text-[10.5px] text-[var(--fg-muted)] truncate max-w-[190px]">
                        {r.title}
                      </div>
                    </div>
                  </div>
                </td>
                <td className="px-2.5 py-2.5 text-right">
                  <span
                    className={cn(
                      "px-2 py-0.5 rounded-md font-semibold text-[11px]",
                      tone === "sim"
                        ? "bg-amber-500/15 text-amber-600 dark:text-amber-300"
                        : "bg-emerald-500/15 text-[var(--positive)]"
                    )}
                  >
                    {r.correlation.toFixed(2)}
                  </span>
                </td>
                <td className={cn("px-2.5 py-2.5 text-right font-semibold", pnlColorClass(r.ret_1y))}>
                  {formatPct(r.ret_1y)}
                </td>
                <td className="px-2.5 py-2.5 text-right">
                  <div className="inline-flex justify-end">
                    <RiskBar value={r.risk_value} compact />
                  </div>
                </td>
                <td className="px-2.5 py-2.5 text-right whitespace-nowrap text-[var(--fg-muted)]">
                  {formatAumShort(r.portfolio_size)}
                </td>
                <td className="px-2 py-2.5 text-right" onClick={(e) => e.stopPropagation()}>
                  <button
                    type="button"
                    onClick={() => onComparePair(fundCode, r.fund_code)}
                    className="p-1.5 rounded-lg text-[var(--fg-subtle)] hover:text-[var(--accent)] hover:bg-[var(--accent-soft)] cursor-pointer"
                    title="Yan yana karşılaştır"
                  >
                    <GitCompareArrows className="w-3.5 h-3.5" />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );

  return (
    <div className="space-y-4">
      <div className="card p-5 flex flex-wrap items-end justify-between gap-3">
        <div className="space-y-2 flex-1 min-w-[240px]">
          <div className="flex items-center gap-2">
            <Dna className="w-4 h-4 text-[var(--accent)]" />
            <h2 className="text-base font-semibold">Fon DNA & Benzer Hareket Eden Fonlar</h2>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <FundPickerInput value={fundCode} onSelect={setFundCode} className="w-[240px]" />
            <div className="inline-flex rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
              {[
                [180, "6A"],
                [365, "1Y"],
                [1095, "3Y"],
              ].map(([d, lbl]) => (
                <button
                  key={String(d)}
                  type="button"
                  onClick={() => setDays(Number(d))}
                  className={cn("px-3 py-1 rounded-full cursor-pointer", days === Number(d) ? "bg-[var(--fg)] text-[var(--bg)] font-semibold" : "text-[var(--fg-muted)]")}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>
        </div>
        {data && (
          <div className="text-right text-xs text-[var(--fg-muted)] tabular-nums">
            <div className="font-semibold text-[var(--fg)]">{data.target.title}</div>
            <div>
              {data.target.category_label} · {data.compared_count.toLocaleString("tr-TR")} fonla
              karşılaştırıldı
            </div>
          </div>
        )}
      </div>

      {err && <div className="card p-4 text-xs text-[var(--negative)]">{err}</div>}
      {loading && !data ? (
        <div className="card p-12 text-center text-xs text-[var(--fg-muted)]">
          Tüm fonlarla günlük korelasyon hesaplanıyor…
        </div>
      ) : data ? (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
          {renderTable(
            "En Benzer Hareket Edenler",
            "Yüksek korelasyon — alternatif veya çakışma riski",
            data.most_similar,
            "sim"
          )}
          {renderTable(
            "En İyi Çeşitlendiriciler",
            "Düşük veya ters korelasyon — risk dengeleme adayları",
            data.best_diversifiers,
            "div"
          )}
        </div>
      ) : null}
    </div>
  );
}
