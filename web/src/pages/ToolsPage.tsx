import { useState } from "react";
import { BacktestTool } from "../components/tools/BacktestTool";
import { DcaTool } from "../components/tools/DcaTool";
import { LumpSumTool } from "../components/tools/LumpSumTool";
import { RiskReturnMapTool } from "../components/tools/RiskReturnMapTool";
import { SimilarFundsTool } from "../components/tools/SimilarFundsTool";
import type { PortfolioSummary } from "../lib/api";
import { cn } from "../lib/format";

type ToolTab = "lump" | "dca" | "backtest" | "map" | "similar";

interface ToolsPageProps {
  summary: PortfolioSummary | null;
  dark: boolean;
  privacyMode: boolean;
  onSelectFund: (code: string) => void;
  onComparePair: (codeA: string, codeB: string) => void;
}

const TOOL_TABS: Array<{ key: ToolTab; label: string }> = [
  { key: "lump", label: "Tek Seferlik" },
  { key: "dca", label: "Düzenli Yatırım" },
  { key: "backtest", label: "Geri Test" },
  { key: "map", label: "Risk & Getiri" },
  { key: "similar", label: "Fon DNA" },
];

export function ToolsPage({
  summary,
  dark,
  privacyMode,
  onSelectFund,
  onComparePair,
}: ToolsPageProps) {
  const [tab, setTab] = useState<ToolTab>("lump");

  return (
    <div className="space-y-5">
      <div className="space-y-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Simülasyonlar</h1>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            Cihazındaki DuckDB üzerinde çalışan kotasız geçmiş test ve korelasyon araçları
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-5 border-b border-[var(--border)]">
          {TOOL_TABS.map(({ key, label }) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={cn("tab-line", tab === key && "tab-line-active")}
            >
              <span>{label}</span>
            </button>
          ))}
        </div>
      </div>

      {tab === "lump" && <LumpSumTool dark={dark} privacyMode={privacyMode} />}
      {tab === "dca" && <DcaTool dark={dark} privacyMode={privacyMode} />}
      {tab === "backtest" && (
        <BacktestTool summary={summary} dark={dark} privacyMode={privacyMode} />
      )}
      {tab === "map" && <RiskReturnMapTool dark={dark} onSelectFund={onSelectFund} />}
      {tab === "similar" && (
        <SimilarFundsTool onSelectFund={onSelectFund} onComparePair={onComparePair} />
      )}
    </div>
  );
}
