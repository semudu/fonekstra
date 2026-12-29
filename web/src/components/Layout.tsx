import { useState, type ReactNode } from "react";
import {
  ArrowLeftRight,
  BarChart3,
  Compass,
  Eye,
  EyeOff,
  Globe,
  LayoutDashboard,
  Moon,
  Plus,
  Settings,
  SlidersHorizontal,
  Sun,
} from "lucide-react";
import type { HydrationStatus, Portfolio } from "../lib/api";
import { cn } from "../lib/format";

export type NavKey = "dashboard" | "funds" | "analysis" | "transactions" | "settings";

const PORTFOLIO_NAV: Array<{ key: NavKey; label: string; icon: typeof LayoutDashboard }> = [
  { key: "dashboard", label: "Genel Bakış", icon: LayoutDashboard },
  { key: "analysis", label: "Analiz", icon: BarChart3 },
  { key: "transactions", label: "İşlemler & CSV", icon: ArrowLeftRight },
];

const GLOBAL_NAV: Array<{ key: NavKey; label: string; icon: typeof LayoutDashboard }> = [
  { key: "funds", label: "Fonlar", icon: Compass },
  { key: "settings", label: "Ayarlar", icon: Settings },
];

const ALL_NAV = [...PORTFOLIO_NAV, ...GLOBAL_NAV];

interface LayoutProps {
  activeNav: NavKey;
  onNav: (k: NavKey) => void;
  portfolios: Portfolio[];
  selectedPortfolio: string | null;
  onSelectPortfolio: (name: string | null) => void;
  onCreatePortfolio: (name: string, description: string) => Promise<void>;
  onOpenPortfolioSettings: () => void;
  ipsBreaches: number;
  mode: "gross" | "net";
  onModeChange: (m: "gross" | "net") => void;
  privacyMode: boolean;
  onTogglePrivacy: () => void;
  dark: boolean;
  onToggleDark: () => void;
  hydration: HydrationStatus | null;
  onOpenActivity: () => void;
  children: ReactNode;
}

export function Layout({
  activeNav,
  onNav,
  portfolios,
  selectedPortfolio,
  onSelectPortfolio,
  onCreatePortfolio,
  onOpenPortfolioSettings,
  ipsBreaches,
  mode,
  onModeChange,
  privacyMode,
  onTogglePrivacy,
  dark,
  onToggleDark,
  hydration,
  onOpenActivity,
  children,
}: LayoutProps) {
  const [showNewPf, setShowNewPf] = useState(false);
  const [newPfName, setNewPfName] = useState("");
  const [newPfDesc, setNewPfDesc] = useState("");
  const [creating, setCreating] = useState(false);
  const [createErr, setCreateErr] = useState<string | null>(null);

  const isPortfolioScoped =
    activeNav === "dashboard" || activeNav === "analysis" || activeNav === "transactions";

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newPfName.trim()) return;
    setCreating(true);
    setCreateErr(null);
    try {
      await onCreatePortfolio(newPfName.trim(), newPfDesc.trim());
      setNewPfName("");
      setNewPfDesc("");
      setShowNewPf(false);
    } catch (err) {
      setCreateErr(err instanceof Error ? err.message : "Oluşturulamadı");
    } finally {
      setCreating(false);
    }
  };

  const r = hydration?.readiness;
  const isBusy = Boolean(hydration?.running || (r?.sync_running && !r?.is_history_complete));
  const needsAttention = Boolean(r?.has_transactions && !r?.is_valuation_ready && !isBusy);
  const statusLabel = isBusy
    ? `Veri %${(r?.history_coverage_pct ?? 0).toFixed(0)}`
    : needsAttention
      ? `${r?.open_prices_missing.length ?? 0} eksik`
      : "Güncel";

  const renderNavBtn = ({ key, label, icon: Icon }: (typeof ALL_NAV)[number]) => {
    const active = activeNav === key;
    return (
      <button
        key={key}
        type="button"
        onClick={() => onNav(key)}
        className={cn(
          "w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13.5px] font-medium transition-colors cursor-pointer",
          active
            ? "bg-[var(--accent-soft)] text-[var(--accent)]"
            : "text-[var(--fg-muted)] hover:bg-[var(--surface-subtle)] hover:text-[var(--fg)]"
        )}
      >
        <Icon className="w-4 h-4 shrink-0" />
        <span>{label}</span>
      </button>
    );
  };

  return (
    <div className="min-h-screen flex bg-[var(--bg)] text-[var(--fg)]">
      {/* Sidebar */}
      <aside className="hidden md:flex w-56 shrink-0 flex-col border-r border-[var(--border)] bg-[var(--surface)] px-3 py-5">
        <div className="flex items-center gap-2.5 px-2.5 mb-7">
          <div className="w-8 h-8 rounded-lg bg-[var(--accent)] text-white flex items-center justify-center font-semibold text-sm">
            f
          </div>
          <div>
            <div className="font-semibold text-[15px] leading-tight tracking-tight">fonekstra</div>
            <div className="text-[11px] text-[var(--fg-muted)]">Yerel Fon Terminali</div>
          </div>
        </div>

        <nav className="flex-1 space-y-5">
          <div className="space-y-1">
            <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
              Portföy
            </div>
            {PORTFOLIO_NAV.map(renderNavBtn)}
          </div>

          <div className="space-y-1">
            <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
              Piyasa & Sistem
            </div>
            {GLOBAL_NAV.map(renderNavBtn)}
          </div>
        </nav>

        <div className="mt-6 pt-4 border-t border-[var(--border)] px-2.5 text-[11px] text-[var(--fg-subtle)] space-y-1">
          <div className="flex items-center justify-between">
            <span>MCP Ucu</span>
            <span className="font-mono text-[var(--fg-muted)]">/mcp</span>
          </div>
          <div className="flex items-center justify-between">
            <span>Depolama</span>
            <span className="text-[var(--fg-muted)]">SQLite + DuckDB</span>
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Context-Aware Top Bar */}
        <header className="sticky top-0 z-20 h-14 border-b border-[var(--border)] bg-[var(--surface)]/90 backdrop-blur px-5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 min-w-0">
            {isPortfolioScoped ? (
              <>
                <select
                  value={selectedPortfolio ?? ""}
                  onChange={(e) => onSelectPortfolio(e.target.value || null)}
                  aria-label="Portföy seç"
                  className="input w-auto min-w-[165px] font-medium py-1.5"
                >
                  <option value="">Tüm Portföyler</option>
                  {portfolios.map((pf) => (
                    <option key={pf.id} value={pf.name}>
                      {pf.name}
                    </option>
                  ))}
                </select>
                {selectedPortfolio && (
                  <button
                    type="button"
                    onClick={onOpenPortfolioSettings}
                    className="btn-ghost py-1.5 px-2.5"
                    title="Seçili portföy ayarları ve limitleri"
                  >
                    <SlidersHorizontal className="w-3.5 h-3.5" />
                    <span className="hidden lg:inline">Limitler</span>
                    {ipsBreaches > 0 && (
                      <span className="ml-0.5 px-1.5 py-0.2 rounded-full bg-red-500/15 text-[var(--negative)] text-[10px] font-semibold">
                        {ipsBreaches}
                      </span>
                    )}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setShowNewPf(true)}
                  className="btn-ghost py-1.5 px-2.5"
                  title="Yeni Portföy"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Portföy</span>
                </button>
              </>
            ) : (
              <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-[var(--surface-subtle)] border border-[var(--border)] text-xs text-[var(--fg-muted)]">
                <Globe className="w-3.5 h-3.5 text-[var(--accent)]" />
                <span>
                  {activeNav === "funds"
                    ? "Genel Piyasa · Tüm TEFAS Fonları"
                    : "Genel Uygulama Ayarları"}
                </span>
              </div>
            )}
          </div>

          <div className="flex items-center gap-2">
            {(activeNav === "dashboard" || activeNav === "analysis") && (
              <div className="hidden sm:inline-flex rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
                <button
                  type="button"
                  onClick={() => onModeChange("net")}
                  className={cn(
                    "px-2.5 py-1 rounded-md transition-colors cursor-pointer",
                    mode === "net"
                      ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs"
                      : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
                  )}
                >
                  Net
                </button>
                <button
                  type="button"
                  onClick={() => onModeChange("gross")}
                  className={cn(
                    "px-2.5 py-1 rounded-md transition-colors cursor-pointer",
                    mode === "gross"
                      ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs"
                      : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
                  )}
                >
                  Brüt
                </button>
              </div>
            )}

            <button
              type="button"
              onClick={onOpenActivity}
              className="btn-ghost py-1.5 px-2.5 text-xs tabular-nums"
              title="Arka plan işleri, veri kaynakları ve canlı log"
            >
              <span
                className={cn(
                  "w-2 h-2 rounded-full",
                  isBusy
                    ? "bg-[var(--accent)] animate-pulse"
                    : needsAttention
                      ? "bg-[var(--warn)]"
                      : "bg-[var(--positive)]"
                )}
              />
              <span>{statusLabel}</span>
            </button>

            <button
              type="button"
              onClick={onTogglePrivacy}
              className="btn-ghost py-1.5 px-2"
              title={privacyMode ? "Tutarları göster" : "Tutarları gizle"}
            >
              {privacyMode ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>

            <button
              type="button"
              onClick={onToggleDark}
              className="btn-ghost py-1.5 px-2"
              title={dark ? "Açık tema" : "Koyu tema"}
            >
              {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>
        </header>

        {/* Mobile nav */}
        <nav className="md:hidden flex overflow-x-auto gap-1 px-4 py-2 border-b border-[var(--border)] bg-[var(--surface)]">
          {ALL_NAV.map(({ key, label }) => (
            <button
              key={key}
              type="button"
              onClick={() => onNav(key)}
              className={cn(
                "shrink-0 px-3 py-1.5 rounded-lg text-xs font-medium",
                activeNav === key
                  ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "text-[var(--fg-muted)]"
              )}
            >
              {label}
            </button>
          ))}
        </nav>

        {/* Content */}
        <main className="flex-1 p-5 md:p-7 max-w-[1440px] w-full mx-auto">{children}</main>
      </div>

      {/* Create Portfolio Modal */}
      {showNewPf && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          onClick={() => setShowNewPf(false)}
        >
          <div className="card w-full max-w-md p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <h2 className="text-base font-semibold mb-1">Yeni Portföy Oluştur</h2>
            <p className="text-xs text-[var(--fg-muted)] mb-4">
              Farklı hedefler için birden fazla bağımsız portföy tanımlayabilirsin.
            </p>
            <form onSubmit={handleCreate} className="space-y-3">
              <div>
                <label className="block text-xs font-medium mb-1">Portföy Adı</label>
                <input
                  className="input"
                  value={newPfName}
                  onChange={(e) => setNewPfName(e.target.value)}
                  placeholder="örn. Uzun Vade Büyüme"
                  autoFocus
                  required
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Açıklama (opsiyonel)</label>
                <input
                  className="input"
                  value={newPfDesc}
                  onChange={(e) => setNewPfDesc(e.target.value)}
                  placeholder="Hisse ve teknoloji ağırlıklı"
                />
              </div>
              {createErr && <div className="text-xs text-[var(--negative)]">{createErr}</div>}
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" className="btn-ghost" onClick={() => setShowNewPf(false)}>
                  Vazgeç
                </button>
                <button type="submit" className="btn-primary" disabled={creating}>
                  {creating ? "Oluşturuluyor…" : "Oluştur"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
