import { useCallback, useEffect, useRef, useState } from "react";
import { ActivityDrawer } from "./components/ActivityDrawer";
import { Layout, type NavKey } from "./components/Layout";
import { LotDrawer } from "./components/LotDrawer";
import { PortfolioSettingsDrawer } from "./components/PortfolioSettingsDrawer";
import {
  api,
  type BenchmarkComparison,
  type HydrationStatus,
  type Portfolio,
  type PortfolioSummary,
  type Position,
} from "./lib/api";
import { AnalysisPage } from "./pages/AnalysisPage";
import { DashboardPage, computeRangeStart } from "./pages/DashboardPage";
import { FundDetailView } from "./pages/FundDetailView";
import { FundsPage } from "./pages/FundsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TransactionsPage } from "./pages/TransactionsPage";

type RangeKey = "1M" | "3M" | "6M" | "YTD" | "1Y" | "ALL";

export default function App() {
  const [nav, setNav] = useState<NavKey>("dashboard");
  const [selectedFundCode, setSelectedFundCode] = useState<string | null>(null);
  const [portfolios, setPortfolios] = useState<Portfolio[]>([]);
  const [selectedPortfolio, setSelectedPortfolio] = useState<string | null>(null);
  const [mode, setMode] = useState<"gross" | "net">("net");
  const [privacyMode, setPrivacyMode] = useState(false);
  const [dark, setDark] = useState(() => localStorage.getItem("fonekstra_theme") === "dark");
  const [range, setRange] = useState<RangeKey>("1Y");

  const [summary, setSummary] = useState<PortfolioSummary | null>(null);
  const [benchmarks, setBenchmarks] = useState<BenchmarkComparison | null>(null);
  const [hydration, setHydration] = useState<HydrationStatus | null>(null);
  const [ipsBreaches, setIpsBreaches] = useState(0);

  const [activityOpen, setActivityOpen] = useState(false);
  const [pfSettingsOpen, setPfSettingsOpen] = useState(false);
  const [syncStarting, setSyncStarting] = useState(false);
  const [drawerPos, setDrawerPos] = useState<Position | null>(null);

  const lastProgressKeyRef = useRef<string>("");
  const autoHydratedRef = useRef(false);

  const activePortfolioObj = portfolios.find((p) => p.name === selectedPortfolio) ?? null;

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    localStorage.setItem("fonekstra_theme", dark ? "dark" : "light");
  }, [dark]);

  const loadPortfolios = useCallback(async () => {
    const res = await api.listPortfolios();
    setPortfolios(res.portfolios);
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
    void loadPortfolios();
    void loadHydration();
  }, [loadPortfolios, loadHydration]);

  useEffect(() => {
    void loadSummary();
    void loadIpsBreaches();
  }, [loadSummary, loadIpsBreaches]);

  useEffect(() => {
    void loadBenchmarks();
  }, [loadBenchmarks]);

  useEffect(() => {
    const active =
      hydration?.running ||
      (hydration?.readiness.sync_running && !hydration?.readiness.is_history_complete);
    if (!active) return;
    const id = window.setInterval(() => {
      void loadHydration();
    }, 3000);
    return () => window.clearInterval(id);
  }, [
    hydration?.running,
    hydration?.readiness.sync_running,
    hydration?.readiness.is_history_complete,
    loadHydration,
  ]);

  const handleNav = (k: NavKey) => {
    setNav(k);
    setSelectedFundCode(null);
  };

  const handleOpenFundDetail = (code: string) => {
    setSelectedFundCode(code.toUpperCase());
  };

  const handleStartSync = async () => {
    setSyncStarting(true);
    try {
      const st = await api.startHydration(true);
      setHydration(st);
    } finally {
      setSyncStarting(false);
    }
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

  return (
    <Layout
      activeNav={nav}
      onNav={handleNav}
      portfolios={portfolios}
      selectedPortfolio={selectedPortfolio}
      onSelectPortfolio={setSelectedPortfolio}
      onCreatePortfolio={handleCreatePortfolio}
      onOpenPortfolioSettings={() => setPfSettingsOpen(true)}
      ipsBreaches={ipsBreaches}
      mode={mode}
      onModeChange={setMode}
      privacyMode={privacyMode}
      onTogglePrivacy={() => setPrivacyMode((p) => !p)}
      dark={dark}
      onToggleDark={() => setDark((d) => !d)}
      hydration={hydration}
      onOpenActivity={() => setActivityOpen(true)}
    >
      {selectedFundCode ? (
        <FundDetailView
          fundCode={selectedFundCode}
          privacyMode={privacyMode}
          dark={dark}
          onBack={() => setSelectedFundCode(null)}
        />
      ) : (
        <>
          {nav === "dashboard" && (
            <DashboardPage
              summary={summary}
              benchmarks={benchmarks}
              mode={mode}
              privacyMode={privacyMode}
              dark={dark}
              range={range}
              onRangeChange={setRange}
              onSelectPosition={setDrawerPos}
              onGoTransactions={() => handleNav("transactions")}
              onQuickCreatePortfolio={() => handleNav("transactions")}
            />
          )}
          {nav === "funds" && <FundsPage onSelectFund={handleOpenFundDetail} />}
          {nav === "analysis" && (
            <AnalysisPage
              selectedPortfolio={selectedPortfolio}
              benchmarks={benchmarks}
              mode={mode}
              privacyMode={privacyMode}
              dark={dark}
            />
          )}
          {nav === "transactions" && (
            <TransactionsPage
              portfolios={portfolios}
              selectedPortfolio={selectedPortfolio}
              privacyMode={privacyMode}
              onDataChanged={() => void handleDataChanged()}
            />
          )}
          {nav === "settings" && (
            <SettingsPage onOpenActivity={() => setActivityOpen(true)} />
          )}
        </>
      )}

      <ActivityDrawer
        open={activityOpen}
        hydration={hydration}
        onClose={() => setActivityOpen(false)}
        onTriggerSync={() => void handleStartSync()}
        syncStarting={syncStarting}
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
        onTaxUpdated={() => {
          void loadSummary().then(() => setDrawerPos(null));
        }}
      />
    </Layout>
  );
}
