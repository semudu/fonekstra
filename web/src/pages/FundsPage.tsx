import { useEffect, useState } from "react";
import { ExposureExplorerView } from "../components/funds/ExposureExplorerView";
import { FoundersView } from "../components/funds/FoundersView";
import { FundCompareView } from "../components/funds/FundCompareView";
import { FundFlowsView } from "../components/funds/FundFlowsView";
import { ManagersView } from "../components/funds/ManagersView";
import { NewFundsView } from "../components/funds/NewFundsView";
import { ScreenerView } from "../components/funds/ScreenerView";
import { cn } from "../lib/format";

export type FundsSubTab =
  | "screener"
  | "exposure"
  | "new"
  | "flows"
  | "compare"
  | "founders"
  | "managers";

interface FundsPageProps {
  onSelectFund: (fundCode: string) => void;
  dark: boolean;
  watchlistCodes: Set<string>;
  onToggleWatchlist: (code: string) => void;
  compareCodes: string[];
  onToggleCompare: (code: string) => void;
  onAddCompare: (code: string) => void;
  onRemoveCompare: (code: string) => void;
  initialSubTab?: FundsSubTab;
  onSubTabChange?: (tab: FundsSubTab) => void;
}

export function FundsPage({
  onSelectFund,
  dark,
  watchlistCodes,
  onToggleWatchlist,
  compareCodes,
  onToggleCompare,
  onAddCompare,
  onRemoveCompare,
  initialSubTab = "screener",
  onSubTabChange,
}: FundsPageProps) {
  const [subTab, setSubTab] = useState<FundsSubTab>(initialSubTab);
  const [selectedFounder, setSelectedFounder] = useState<string>("");

  useEffect(() => {
    setSubTab(initialSubTab);
  }, [initialSubTab]);

  const switchTab = (next: FundsSubTab) => {
    setSubTab(next);
    onSubTabChange?.(next);
  };

  const tabs: Array<{ key: FundsSubTab; label: string; badge?: number }> = [
    { key: "screener", label: "Tüm Fonlar" },
    { key: "exposure", label: "Sektör & İçerik" },
    { key: "new", label: "Yeni Açılanlar" },
    { key: "flows", label: "Nakit Akışı" },
    {
      key: "compare",
      label: "Karşılaştırma",
      badge: compareCodes.length > 0 ? compareCodes.length : undefined,
    },
    { key: "founders", label: "Yönetim Şirketleri" },
    { key: "managers", label: "Yöneticiler" },
  ];

  return (
    <div className="space-y-5">
      <div className="space-y-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Fon Piyasası</h1>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            TEFAS & BEFAS yerel veritabanı üzerinde filtreleme, karşılaştırma ve akış analizi
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-5 border-b border-[var(--border)]">
          {tabs.map(({ key, label, badge }) => (
            <button
              key={key}
              type="button"
              onClick={() => switchTab(key)}
              className={cn("tab-line", subTab === key && "tab-line-active")}
            >
              <span>{label}</span>
              {badge !== undefined && (
                <span className="text-[10.5px] px-1.5 py-0 rounded bg-[var(--accent-soft)] text-[var(--accent)] font-semibold tabular-nums">
                  {badge}
                </span>
              )}
            </button>
          ))}
        </div>
      </div>

      {subTab === "screener" && (
        <ScreenerView
          initialFounder={selectedFounder}
          onSelectFund={onSelectFund}
          watchlistCodes={watchlistCodes}
          onToggleWatchlist={onToggleWatchlist}
          compareCodes={compareCodes}
          onToggleCompare={onToggleCompare}
        />
      )}
      {subTab === "exposure" && <ExposureExplorerView onSelectFund={onSelectFund} />}
      {subTab === "new" && (
        <NewFundsView
          onSelectFund={onSelectFund}
          watchlistCodes={watchlistCodes}
          onToggleWatchlist={onToggleWatchlist}
          compareCodes={compareCodes}
          onToggleCompare={onToggleCompare}
        />
      )}
      {subTab === "flows" && (
        <FundFlowsView
          onSelectFund={onSelectFund}
          watchlistCodes={watchlistCodes}
          onToggleWatchlist={onToggleWatchlist}
          compareCodes={compareCodes}
          onToggleCompare={onToggleCompare}
        />
      )}
      {subTab === "compare" && (
        <FundCompareView
          codes={compareCodes}
          dark={dark}
          onAddCode={onAddCompare}
          onRemoveCode={onRemoveCompare}
          onSelectFund={onSelectFund}
        />
      )}
      {subTab === "founders" && (
        <FoundersView
          onSelectFund={onSelectFund}
          onBrowseFounder={(founder) => {
            setSelectedFounder(founder);
            switchTab("screener");
          }}
        />
      )}
      {subTab === "managers" && <ManagersView onSelectFund={onSelectFund} />}
    </div>
  );
}
