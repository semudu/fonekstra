import { useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { EChart } from "../EChart";
import type { PortfolioBreakdown, PortfolioLookthroughExposure } from "../../lib/api";
import { cn, formatTLCompact } from "../../lib/format";

const RING_PALETTE = [
  "#38bdf8", // sky
  "#2dd4bf", // teal
  "#818cf8", // indigo
  "#a78bfa", // violet
  "#fbbf24", // amber
  "#fb7185", // coral
  "#34d399", // emerald
];

interface AllocationBarCardProps {
  breakdown?: PortfolioBreakdown;
  lookthrough?: PortfolioLookthroughExposure | null;
  privacyMode: boolean;
  dark?: boolean;
}

export function AllocationBarCard({
  breakdown,
  lookthrough,
  privacyMode,
  dark = false,
}: AllocationBarCardProps) {
  const [view, setView] = useState<"category" | "sector" | "country" | "founder">("category");
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);

  const hasLookthrough = Boolean(lookthrough && (lookthrough.sectors.length > 0 || lookthrough.founders.length > 0));
  const rows =
    view === "category"
      ? (breakdown?.by_category ?? [])
      : view === "sector"
        ? (lookthrough?.sectors ?? breakdown?.by_asset_class ?? [])
        : view === "country"
          ? (lookthrough?.countries ?? [])
          : (lookthrough?.founders ?? []);
  const topRows = rows.slice(0, 6);
  const restPct = rows.slice(6).reduce((acc, r) => acc + r.pct, 0);
  const restTl = rows.slice(6).reduce((acc, r) => acc + r.value_tl, 0);
  const displayRows =
    restPct > 0.2
      ? [...topRows, { label: "Diğer", value_tl: restTl, pct: Number(restPct.toFixed(2)) }]
      : topRows;

  const partPct = breakdown?.participation_pct ?? 0;

  const activeSlice =
    hoveredIdx !== null && displayRows[hoveredIdx]
      ? displayRows[hoveredIdx]
      : displayRows[0] ?? null;

  const donutOption = useMemo<EChartsOption>(() => {
    return {
      tooltip: {
        trigger: "item",
        backgroundColor: dark ? "#0f1523" : "#ffffff",
        borderColor: dark ? "rgba(148,163,184,0.22)" : "rgba(15,23,42,0.1)",
        textStyle: { color: dark ? "#f1f5f9" : "#0f172a", fontSize: 12 },
        formatter: (p: unknown) => {
          const item = p as { name?: string; value?: number; data?: { value_tl?: number } };
          const tl = formatTLCompact(item.data?.value_tl, privacyMode);
          return `<div style="font-weight:600;margin-bottom:2px">${item.name ?? ""}</div><div style="opacity:.85">${tl} · <b>%${Number(item.value ?? 0).toFixed(1)}</b></div>`;
        },
      },
      series: [
        {
          type: "pie",
          radius: ["62%", "86%"],
          center: ["50%", "50%"],
          avoidLabelOverlap: true,
          padAngle: 2,
          itemStyle: {
            borderRadius: 6,
            borderColor: dark ? "#181e2d" : "#ffffff",
            borderWidth: 2,
          },
          label: { show: false },
          emphasis: {
            scale: true,
            scaleSize: 5,
          },
          data: displayRows.map((row, idx) => ({
            name: row.label,
            value: Number(row.pct.toFixed(2)),
            value_tl: row.value_tl,
            itemStyle: {
              color: RING_PALETTE[idx % RING_PALETTE.length],
              opacity: hoveredIdx === null || hoveredIdx === idx ? 1 : 0.35,
            },
          })),
        },
      ],
    };
  }, [displayRows, dark, privacyMode, hoveredIdx]);

  return (
    <div className="card p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold tracking-tight">Portföy Yapısı</h2>
          <p className="text-[11px] text-[var(--fg-subtle)]">
            {view === "category"
              ? "Fon kategorisine göre"
              : view === "sector"
                ? "Dolaylı sektör dağılımı"
                : view === "country"
                  ? "Dolaylı ülke & piyasa dağılımı"
                  : "Yönetim şirketine (PYŞ) göre"}
          </p>
        </div>
        <div className="seg-group">
          {(
            hasLookthrough
              ? ([
                  ["category", "Tür"],
                  ["sector", "Sektör"],
                  ["country", "Ülke"],
                  ["founder", "PYŞ"],
                ] as const)
              : ([
                  ["category", "Kategori"],
                  ["sector", "Varlık"],
                ] as const)
          ).map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              onClick={() => {
                setView(k);
                setHoveredIdx(null);
              }}
              className={cn("seg-btn px-2 py-0.5 text-[11px]", view === k && "seg-btn-active")}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      {displayRows.length > 0 ? (
        <div className="relative h-[185px] flex items-center justify-center">
          <EChart option={donutOption} height={185} dark={dark} />
          {activeSlice && (
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center px-6">
              <div className="text-[10.5px] text-[var(--fg-muted)] truncate max-w-[110px]">
                {activeSlice.label}
              </div>
              <div className="font-display text-lg font-bold tabular-nums text-[var(--fg)] leading-tight">
                %{activeSlice.pct.toFixed(1).replace(".", ",")}
              </div>
              <div className="text-[10px] text-[var(--fg-subtle)] tabular-nums">
                {formatTLCompact(activeSlice.value_tl, privacyMode)}
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="h-[185px] rounded-xl bg-[var(--surface-subtle)]/50 flex items-center justify-center text-xs text-[var(--fg-muted)]">
          Dağılım verisi yok
        </div>
      )}

      <div className="space-y-1.5 text-[12px] tabular-nums">
        {displayRows.map((row, idx) => {
          const color = RING_PALETTE[idx % RING_PALETTE.length];
          const active = hoveredIdx === idx;
          return (
            <div
              key={row.label}
              onMouseEnter={() => setHoveredIdx(idx)}
              onMouseLeave={() => setHoveredIdx(null)}
              className={cn(
                "flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-xl transition-colors cursor-default",
                active ? "bg-[var(--surface-subtle)]" : "hover:bg-[var(--surface-subtle)]/65"
              )}
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <span
                  className="w-2.5 h-2.5 rounded-full shrink-0"
                  style={{ backgroundColor: color, boxShadow: `0 0 8px ${color}55` }}
                />
                <span className="truncate font-medium text-[var(--fg)]">{row.label}</span>
              </div>
              <div className="flex items-center gap-3 shrink-0">
                <span className="text-[11px] text-[var(--fg-subtle)]">
                  {formatTLCompact(row.value_tl, privacyMode)}
                </span>
                <span className="font-semibold w-11 text-right text-[var(--fg)]">
                  %{row.pct.toFixed(row.pct >= 10 ? 1 : 1).replace(".", ",")}
                </span>
              </div>
            </div>
          );
        })}
      </div>

      <div className="pt-3 border-t border-[var(--border)] flex items-center justify-between text-xs">
        <span className="text-[var(--fg-muted)]">Katılım fonu payı</span>
        <span className="font-semibold tabular-nums px-2 py-0.5 rounded-full bg-emerald-500/12 text-emerald-600 dark:text-emerald-300 text-[11px]">
          %{partPct.toFixed(1).replace(".", ",")}
        </span>
      </div>
    </div>
  );
}
