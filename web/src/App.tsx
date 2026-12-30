import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { GitCompareArrows, X } from "lucide-react";
import { ActivityDrawer } from "./components/ActivityDrawer";
import { CommandPalette } from "./components/CommandPalette";
import { InstrumentDrawer } from "./components/funds/InstrumentDrawer";
import { Layout, type NavKey } from "./components/Layout";
import { LockScreen } from "./components/LockScreen";
import { LotDrawer } from "./components/LotDrawer";
import { PortfolioSettingsDrawer } from "./components/PortfolioSettingsDrawer";
import { QuickTradeModal } from "./components/QuickTradeModal";
import {
  api,
  type BenchmarkComparison,
  type HydrationStatus,
  type Portfolio,
  type PortfolioSummary,
  type Position,
  type SecurityStatus,
  type WatchlistResponse,
} from "./lib/api";
import { DashboardPage, computeRangeStart } from "./pages/DashboardPage";
import type { FundsSubTab } from "./pages/FundsPage";
import type { SettingsTab } from "./pages/SettingsPage";

const FundDetailView = lazy(() =>
  import("./pages/FundDetailView").then((m) => ({ default: m.FundDetailView }))
);
const FundsPage = lazy(() => import("./pages/FundsPage").then((m) => ({ default: m.FundsPage })));
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);
const TransactionsPage = lazy(() =>
  import("./pages/TransactionsPage").then((m) => ({ default: m.TransactionsPage }))
);
const WatchlistPage = lazy(() =>
  import("./pages/WatchlistPage").then((m) => ({ default: m.WatchlistPage }))
);
const ToolsPage = lazy(() =>
  import("./pages/ToolsPage").then((m) => ({ default: m.ToolsPage }))
);

function PageFallback() {
  return (
    <div className="py-16 text-center text-xs text-[var(--fg-muted)]">Sayfa yükleniyor…</div>
  );
}

type RangeKey = "1M" | "3M" | "6M" | "YTD" | "1Y" | "ALL";

export default function App() {
  const [nav, setNav] = useState<NavKey>("dashboard");
  const [fundsSubTab, setFundsSubTab] = useState<FundsSubTab>("screener");
  const [settingsTab, setSettingsTab] = useState<SettingsTab>("tax");
  const [selectedFundCode, setSelectedFundCode] = useState<string | null>(null);
  const [portfolios, setPortfolios] = useState<Portfolio[]>([]);
  const [selectedPortfolio, setSelectedPortfolio] = useState<string | null>(null);
  const [mode, setMode] = useState<"gross" | "net">("net");
  const [privacyMode, setPrivacyMode] = useState(false);
  const [dark, setDark] = useState(() => localStorage.getItem("fonekstra_theme") === "dark");
  const [range, setRange] = useState<RangeKey>("1Y");

  const [security, setSecurity] = useState<SecurityStatus | null>(null);
  const [secChecked, setSecChecked] = useState(false);

  const [summary, setSummary] = useState<PortfolioSummary | null>(null);
  const [benchmarks, setBenchmarks] = useState<BenchmarkComparison | null>(null);
  const [hydration, setHydration] = useState<HydrationStatus | null>(null);
  const [ipsBreaches, setIpsBreaches] = useState(0);

  const [watchlistCodes, setWatchlistCodes] = useState<Set<string>>(new Set());
  const [watchlistSummary, setWatchlistSummary] = useState<WatchlistResponse | null>(null);
  const [compareCodes, setCompareCodes] = useState<string[]>([]);
  const [cmdOpen, setCmdOpen] = useState(false);

  const [activityOpen, setActivityOpen] = useState(false);
  const [pfSettingsOpen, setPfSettingsOpen] = useState(false);
  const [quickTrade, setQuickTrade] = useState<{
    open: boolean;
    fundCode?: string;
    txType?: "BUY" | "SELL";
    units?: number | null;
    closePosition?: boolean;
  }>({ open: false });
  const [drawerPos, setDrawerPos] = useState<Position | null>(null);
  const [activeInstrument, setActiveInstrument] = useState<string | null>(null);

  const lastProgressKeyRef = useRef<string>("");
  const autoHydratedRef = useRef(false);

  const activePortfolioObj = portfolios.find((p) => p.name === selectedPortfolio) ?? null;
  const isUnlocked =
    secChecked && (!security?.password_enabled || (security.authenticated && !security.locked));

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("fonekstra_theme", dark ? "dark" : "light");
  }, [dark]);

  // Global Ctrl+K / Cmd+K Command Palette shortcut
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (isUnlocked) setCmdOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isUnlocked]);

  useEffect(() => {
    api
      .getSecurityStatus()
      .then((st) => setSecurity(st))
      .catch(() => setSecurity(null))
      .finally(() => setSecChecked(true));
  }, []);

  const loadPortfolios = useCallback(async () => {
    const res = await api.listPortfolios();
    setPortfolios(res.portfolios);
  }, []);

  const loadWatchlistCodes = useCallback(async () => {
    try {
      const res = await api.getWatchlist();
      setWatchlistCodes(new Set(res.items.map((x) => x.fund_code)));
      setWatchlistSummary(res);
    } catch {
      // ignore transient error
    }
  }, []);

  const loadSummary = useCallback(async () => {
    const data = await api.getSummary(selectedPortfolio, false);
    setSummary(data);
  }, [selectedPortfolio]);

  const loadBenchmarks = useCallback(async () => {
    const start = computeRangeStart(range);
    const data = await api.getBenchmarks(selectedPortfolio, {
      start_date: start,
      refresh: false,
      fetch_live: false,
    });
    setBenchmarks(data);
  }, [selectedPortfolio, range]);

  const loadIpsBreaches = useCallback(async () => {
    if (!selectedPortfolio) {
      setIpsBreaches(0);
      return;
    }
    try {
      const res = await api.getIps(selectedPortfolio, false);
      setIpsBreaches(res.compliance?.breaches ?? 0);
    } catch {
      setIpsBreaches(0);
    }
  }, [selectedPortfolio]);

  const loadHydration = useCallback(async () => {
    try {
      const st = await api.getHydrationStatus();
      setHydration(st);
      if (
        !autoHydratedRef.current &&
        st.readiness.has_transactions &&
        !st.running &&
        (!st.readiness.is_valuation_ready ||
          st.readiness.open_profiles_missing.length > 0 ||
          st.readiness.benchmarks_ready < st.readiness.benchmarks_total)
      ) {
        autoHydratedRef.current = true;
        void api.startHydration(true).then(setHydration).catch(() => {});
      }
      const key = [
        st.readiness.open_prices_ready,
        st.readiness.open_profiles_ready,
        st.readiness.benchmarks_ready,
        st.readiness.history_earliest_date ?? "",
        st.stage,
      ].join("|");
      if (lastProgressKeyRef.current && lastProgressKeyRef.current !== key) {
        void loadSummary();
        void loadBenchmarks();
      }
      lastProgressKeyRef.current = key;
    } catch {
      // ignore transient polling error
    }
  }, [loadSummary, loadBenchmarks]);

  useEffect(() => {
    if (!isUnlocked) return;
    void loadPortfolios();
    void loadHydration();
    void loadWatchlistCodes();
  }, [isUnlocked, loadPortfolios, loadHydration, loadWatchlistCodes]);

  useEffect(() => {
    if (!isUnlocked) return;
    void loadSummary();
    void loadIpsBreaches();
  }, [isUnlocked, loadSummary, loadIpsBreaches]);

  useEffect(() => {
    if (!isUnlocked) return;
    void loadBenchmarks();
  }, [isUnlocked, loadBenchmarks]);

  useEffect(() => {
    if (!isUnlocked) return;
    const hydrationBusy =
      hydration?.running ||
      (hydration?.readiness.sync_running && !hydration?.readiness.is_history_complete);
    const enricherBusy = Boolean(
      hydration?.readiness.enricher?.running &&
        !hydration?.readiness.enricher?.paused &&
        hydration?.readiness.enricher?.phase !== "complete"
    );
    if (!hydrationBusy && !enricherBusy) return;
    const intervalMs = hydrationBusy ? 4000 : 30000;
    const id = window.setInterval(() => {
      if (!document.hidden) void loadHydration();
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [
    isUnlocked,
    hydration?.running,
    hydration?.readiness.sync_running,
    hydration?.readiness.is_history_complete,
    hydration?.readiness.enricher?.running,
    hydration?.readiness.enricher?.paused,
    hydration?.readiness.enricher?.phase,
    loadHydration,
  ]);

  const handleToggleWatchlist = useCallback((rawCode: string) => {
    const code = rawCode.trim().toUpperCase();
    setWatchlistCodes((prev) => {
      const next = new Set(prev);
      const exists = next.has(code);
      if (exists) {
        next.delete(code);
        void api.removeWatchlist(code).catch(() => void loadWatchlistCodes());
      } else {
        next.add(code);
        void api.addWatchlist(code).catch(() => void loadWatchlistCodes());
      }
      return next;
    });
  }, [loadWatchlistCodes]);

  const handleToggleCompare = useCallback((rawCode: string) => {
    const code = rawCode.trim().toUpperCase();
    setCompareCodes((prev) => {
      if (prev.includes(code)) return prev.filter((c) => c !== code);
      if (prev.length >= 5) return prev;
      return [...prev, code];
    });
  }, []);

  const handleAddCompare = useCallback((rawCode: string) => {
    const code = rawCode.trim().toUpperCase();
    setCompareCodes((prev) => (prev.includes(code) || prev.length >= 5 ? prev : [...prev, code]));
  }, []);

  const handleRemoveCompare = useCallback((rawCode: string) => {
    const code = rawCode.trim().toUpperCase();
    setCompareCodes((prev) => prev.filter((c) => c !== code));
  }, []);

  const handleUnlock = async (password: string) => {
    const st = await api.unlockVault(password);
    setSecurity(st);
  };

  const handleLock = async () => {
    const st = await api.lockVault();
    setSecurity(st);
    setPortfolios([]);
    setSummary(null);
    setBenchmarks(null);
  };

  const handleNav = (k: NavKey) => {
    setNav(k);
    setSelectedFundCode(null);
  };

  const handleOpenFundDetail = (code: string) => {
    setSelectedFundCode(code.toUpperCase());
  };

  const handleCreatePortfolio = async (name: string, description: string) => {
    await api.createPortfolio({ name, description });
    await loadPortfolios();
    setSelectedPortfolio(name);
  };

  const handleDataChanged = async () => {
    await Promise.all([
      loadPortfolios(),
      loadSummary(),
      loadBenchmarks(),
      loadIpsBreaches(),
      loadHydration(),
    ]);
  };

  if (!secChecked) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[var(--bg)] text-xs text-[var(--fg-muted)]">
        Yükleniyor…
      </div>
    );
  }

  if (security?.password_enabled && (!security.authenticated || security.locked)) {
    return <LockScreen onUnlock={handleUnlock} />;
  }

  const showCompareTray =
    compareCodes.length > 0 && !(nav === "funds" && fundsSubTab === "compare" && !selectedFundCode);

  return (
    <Layout
      activeNav={nav}
      onNav={handleNav}
      selectedPortfolio={selectedPortfolio}
      privacyMode={privacyMode}
      onTogglePrivacy={() => setPrivacyMode((p) => !p)}
      dark={dark}
      onToggleDark={() => setDark((d) => !d)}
      hydration={hydration}
      onOpenActivity={() => setActivityOpen(true)}
      passwordEnabled={Boolean(security?.password_enabled)}
      onLockVault={() => void handleLock()}
      watchlistCount={watchlistCodes.size}
      onOpenCommandPalette={() => setCmdOpen(true)}
      onOpenFundDetail={handleOpenFundDetail}
    >
      <Suspense fallback={<PageFallback />}>
        {selectedFundCode ? (
          <FundDetailView
            fundCode={selectedFundCode}
            privacyMode={privacyMode}
            dark={dark}
            onBack={() => setSelectedFundCode(null)}
            onSelectFund={handleOpenFundDetail}
            onSelectInstrument={setActiveInstrument}
            isWatchlisted={watchlistCodes.has(selectedFundCode)}
            onToggleWatchlist={handleToggleWatchlist}
            isInCompare={compareCodes.includes(selectedFundCode)}
            onToggleCompare={handleToggleCompare}
          />
        ) : (
          <>
            {nav === "dashboard" && (
              <DashboardPage
                portfolios={portfolios}
                selectedPortfolio={selectedPortfolio}
                onSelectPortfolio={setSelectedPortfolio}
                onCreatePortfolio={handleCreatePortfolio}
                onOpenPortfolioSettings={() => setPfSettingsOpen(true)}
                ipsBreaches={ipsBreaches}
                summary={summary}
                benchmarks={benchmarks}
                mode={mode}
                onModeChange={setMode}
                privacyMode={privacyMode}
                dark={dark}
                range={range}
                onRangeChange={setRange}
                onSelectPosition={setDrawerPos}
                onOpenFundDetail={handleOpenFundDetail}
                onSelectInstrument={setActiveInstrument}
                onOpenWatchlist={() => handleNav("watchlist")}
                watchlistPreview={watchlistSummary}
                onOpenQuickTrade={() => setQuickTrade({ open: true })}
                onGoTransactions={() => handleNav("transactions")}
              />
            )}
            {nav === "watchlist" && (
              <WatchlistPage
                onSelectFund={handleOpenFundDetail}
                onWatchlistChanged={setWatchlistCodes}
                compareCodes={compareCodes}
                onToggleCompare={handleToggleCompare}
                onGoScreener={() => {
                  setFundsSubTab("screener");
                  handleNav("funds");
                }}
              />
            )}
            {nav === "funds" && (
              <FundsPage
                onSelectFund={handleOpenFundDetail}
                dark={dark}
                watchlistCodes={watchlistCodes}
                onToggleWatchlist={handleToggleWatchlist}
                compareCodes={compareCodes}
                onToggleCompare={handleToggleCompare}
                onAddCompare={handleAddCompare}
                onRemoveCompare={handleRemoveCompare}
                initialSubTab={fundsSubTab}
                onSubTabChange={setFundsSubTab}
              />
            )}
            {nav === "tools" && (
              <ToolsPage
                summary={summary}
                dark={dark}
                privacyMode={privacyMode}
                onSelectFund={handleOpenFundDetail}
                onComparePair={(a, b) => {
                  setCompareCodes([a.toUpperCase(), b.toUpperCase()]);
                  setFundsSubTab("compare");
                  handleNav("funds");
                }}
              />
            )}
            {nav === "transactions" && (
              <TransactionsPage
                portfolios={portfolios}
                selectedPortfolio={selectedPortfolio}
                onSelectPortfolio={setSelectedPortfolio}
                onCreatePortfolio={handleCreatePortfolio}
                privacyMode={privacyMode}
                onOpenFundDetail={handleOpenFundDetail}
                onDataChanged={() => void handleDataChanged()}
              />
            )}
            {nav === "settings" && (
              <SettingsPage
                initialTab={settingsTab}
                onOpenActivity={() => setActivityOpen(true)}
                onSecurityChanged={setSecurity}
              />
            )}
          </>
        )}
      </Suspense>

      {/* Floating Compare Tray */}
      {showCompareTray && (
        <div className="fixed bottom-5 right-5 z-30 flex items-center gap-2 px-3.5 py-2.5 rounded-2xl border border-[var(--border-strong)] bg-[var(--surface-elevated)] shadow-2xl">
          <div className="flex items-center gap-1.5">
            {compareCodes.map((c) => (
              <span
                key={c}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[var(--accent-soft)] text-[var(--accent)] text-[11px] font-mono font-semibold"
              >
                {c}
                <button
                  type="button"
                  onClick={() => handleRemoveCompare(c)}
                  className="hover:text-[var(--negative)] cursor-pointer"
                >
                  <X className="w-3 h-3" />
                </button>
              </span>
            ))}
          </div>
          <button
            type="button"
            onClick={() => {
              setFundsSubTab("compare");
              handleNav("funds");
            }}
            className="btn-primary rounded-full py-1.5 px-3 text-xs"
          >
            <GitCompareArrows className="w-3.5 h-3.5" />
            Karşılaştır ({compareCodes.length})
          </button>
          <button
            type="button"
            onClick={() => setCompareCodes([])}
            className="p-1 text-[var(--fg-subtle)] hover:text-[var(--fg)] cursor-pointer"
            title="Temizle"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      <QuickTradeModal
        open={quickTrade.open}
        portfolios={portfolios}
        positions={summary?.positions ?? []}
        defaultPortfolio={selectedPortfolio}
        defaultFundCode={quickTrade.fundCode}
        defaultTxType={quickTrade.txType}
        defaultUnits={quickTrade.units}
        closePosition={quickTrade.closePosition}
        onClose={() => setQuickTrade({ open: false })}
        onSaved={() => void handleDataChanged()}
      />

      <CommandPalette
        open={cmdOpen}
        onClose={() => setCmdOpen(false)}
        onSelectFund={handleOpenFundDetail}
        onSelectInstrument={setActiveInstrument}
        watchlistCodes={watchlistCodes}
        onToggleWatchlist={handleToggleWatchlist}
      />

      <InstrumentDrawer
        instrumentKey={activeInstrument}
        dark={dark}
        onClose={() => setActiveInstrument(null)}
        onSelectFund={handleOpenFundDetail}
      />

      <ActivityDrawer
        open={activityOpen}
        hydration={hydration}
        onClose={() => setActivityOpen(false)}
        onOpenScheduleSettings={() => {
          setSettingsTab("schedule");
          handleNav("settings");
        }}
      />

      <PortfolioSettingsDrawer
        open={pfSettingsOpen}
        portfolio={activePortfolioObj}
        privacyMode={privacyMode}
        onClose={() => setPfSettingsOpen(false)}
        onUpdated={(newName) => {
          void loadPortfolios().then(() => {
            if (newName) setSelectedPortfolio(newName);
          });
          void loadSummary();
          void loadIpsBreaches();
        }}
      />

      <LotDrawer
        position={drawerPos}
        selectedPortfolio={selectedPortfolio}
        privacyMode={privacyMode}
        onClose={() => setDrawerPos(null)}
        onOpenFundDetail={handleOpenFundDetail}
        onQuickTrade={(preset) => {
          setDrawerPos(null);
          setQuickTrade({ open: true, ...preset });
        }}
        onTaxUpdated={() => {
          void loadSummary().then(() => setDrawerPos(null));
        }}
      />
    </Layout>
  );
}
