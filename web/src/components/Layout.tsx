import { useEffect, useState, type ReactNode } from "react";
import {
  Activity,
  ArrowLeftRight,
  Calculator,
  Compass,
  Eye,
  EyeOff,
  LayoutDashboard,
  Lock,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  Star,
  Sun,
} from "lucide-react";
import type { HydrationStatus } from "../lib/api";
import { cn } from "../lib/format";
import { NotificationsPopover } from "./NotificationsPopover";
import { FonekstraLogo } from "./ui/FonekstraLogo";

export type NavKey =
  | "dashboard"
  | "watchlist"
  | "funds"
  | "tools"
  | "transactions"
  | "settings";

const PORTFOLIO_NAV: Array<{ key: NavKey; label: string; icon: typeof LayoutDashboard }> = [
  { key: "dashboard", label: "Portföyüm", icon: LayoutDashboard },
  { key: "watchlist", label: "İzleme Listesi", icon: Star },
  { key: "transactions", label: "İşlemler", icon: ArrowLeftRight },
];

const GLOBAL_NAV: Array<{ key: NavKey; label: string; icon: typeof LayoutDashboard }> = [
  { key: "funds", label: "Fon Piyasası", icon: Compass },
  { key: "tools", label: "Simülasyonlar", icon: Calculator },
];

const ALL_NAV = [...PORTFOLIO_NAV, ...GLOBAL_NAV];

const SIDEBAR_STORAGE_KEY = "fonekstra_sidebar_collapsed";

const NARROW_QUERY = "(max-width: 1279px)";

/** Dar pencerede panel kendiliğinden kapanır; geniş pencerede kayıtlı tercih geçerlidir. */
function useSidebar() {
  const [narrow, setNarrow] = useState(() => window.matchMedia(NARROW_QUERY).matches);
  const [saved, setSaved] = useState(() => localStorage.getItem(SIDEBAR_STORAGE_KEY) === "1");
  // Dar pencerede elle açma geçicidir, kayıtlı tercihi değiştirmez.
  const [openWhileNarrow, setOpenWhileNarrow] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia(NARROW_QUERY);
    const onChange = () => {
      setNarrow(mq.matches);
      setOpenWhileNarrow(false);
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const collapsed = narrow ? !openWhileNarrow : saved;
  const toggle = () => {
    if (narrow) setOpenWhileNarrow((v) => !v);
    else {
      localStorage.setItem(SIDEBAR_STORAGE_KEY, saved ? "0" : "1");
      setSaved(!saved);
    }
  };
  return [collapsed, toggle] as const;
}

interface LayoutProps {
  activeNav: NavKey;
  onNav: (k: NavKey) => void;
  selectedPortfolio: string | null;
  privacyMode: boolean;
  onTogglePrivacy: () => void;
  dark: boolean;
  onToggleDark: () => void;
  hydration: HydrationStatus | null;
  onOpenActivity: () => void;
  passwordEnabled?: boolean;
  onLockVault?: () => void;
  watchlistCount?: number;
  onOpenCommandPalette?: () => void;
  onOpenFundDetail?: (fundCode: string) => void;
  children: ReactNode;
}

export function Layout({
  activeNav,
  onNav,
  selectedPortfolio,
  privacyMode,
  onTogglePrivacy,
  dark,
  onToggleDark,
  hydration,
  onOpenActivity,
  passwordEnabled = false,
  onLockVault,
  watchlistCount = 0,
  onOpenCommandPalette,
  onOpenFundDetail,
  children,
}: LayoutProps) {
  const [collapsed, toggleSidebar] = useSidebar();
  const r = hydration?.readiness;
  const isBusy = Boolean(hydration?.running || (r?.sync_running && !r?.is_history_complete));
  const needsAttention = Boolean(r?.has_transactions && !r?.is_valuation_ready && !isBusy);
  const enricherActive = Boolean(
    r?.enricher?.running && !r?.enricher?.paused && r?.enricher?.phase !== "complete"
  );
  const openTotal = r?.open_funds_count ?? 0;
  const openToday = r?.open_today_priced ?? 0;
  const mktTotal = r?.market_active_total ?? 0;
  const mktToday = r?.market_today_priced ?? 0;
  const mktPct = mktTotal > 0 ? Math.round((mktToday / mktTotal) * 100) : 0;

  const statusTitle =
    mktTotal > 0
      ? `Veri Akışı & Sistem Durumu · Son gün: ${r?.market_latest_date ?? "—"} · Portföy ${openToday}/${openTotal} · Piyasa %${mktPct}${
          enricherActive ? " · Arka plan güncellemesi aktif" : ""
        }`
      : "Veri Akışı & Sistem Durumu";

  const renderNavBtn = ({ key, label, icon: Icon }: (typeof ALL_NAV)[number]) => {
    const active = activeNav === key;
    return (
      <button
        key={key}
        type="button"
        onClick={() => onNav(key)}
        title={collapsed ? label : undefined}
        aria-label={label}
        className={cn(
          "group relative w-full flex items-center gap-2.5 py-2.5 rounded-xl text-[13.5px] font-medium transition-all cursor-pointer",
          collapsed ? "justify-center px-0" : "px-3",
          active
            ? "bg-[var(--accent-soft)] text-[var(--accent)] font-semibold shadow-xs"
            : "text-[var(--fg-muted)] hover:bg-[var(--surface-subtle)]/80 hover:text-[var(--fg)]"
        )}
      >
        {active && (
          <span
            className="absolute left-0 top-2 bottom-2 w-[3px] rounded-r-full bg-[var(--accent)]"
            aria-hidden="true"
          />
        )}
        <Icon
          className={cn(
            "w-4 h-4 shrink-0 transition-colors",
            active ? "text-[var(--accent)]" : "text-[var(--fg-subtle)] group-hover:text-[var(--fg)]"
          )}
        />
        {!collapsed && <span className="flex-1 text-left">{label}</span>}
        {!collapsed && key === "watchlist" && watchlistCount > 0 && (
          <span
            className={cn(
              "text-[10.5px] font-semibold tabular-nums px-1.5 py-0.5 rounded-full",
              active
                ? "bg-[var(--accent)]/20 text-[var(--accent)]"
                : "bg-[var(--surface-subtle)] text-[var(--fg-muted)]"
            )}
          >
            {watchlistCount}
          </span>
        )}
      </button>
    );
  };

  return (
    <div className="min-h-screen flex bg-transparent text-[var(--fg)]">
      {/* Sidebar */}
      <aside
        className={cn(
          "hidden md:flex sticky top-0 h-screen overflow-y-auto overflow-x-hidden shrink-0 flex-col border-r border-[var(--border)] bg-[var(--surface)] py-5 transition-[width] duration-200",
          collapsed ? "w-16 px-2" : "w-58 px-3.5"
        )}
      >
        <div className={cn("flex items-center gap-3 mb-7", collapsed ? "justify-center" : "px-2")}>
          <FonekstraLogo size={36} className="shrink-0 drop-shadow-sm" />
          {!collapsed && (
            <div>
              <div className="font-display font-bold text-[15.5px] leading-tight tracking-tight">
                fonekstra
              </div>
              <div className="text-[10.5px] text-[var(--fg-subtle)]">Yerel Portföy & Fon</div>
            </div>
          )}
        </div>

        <nav className="flex-1 space-y-6">
          <div className="space-y-1">
            {!collapsed && (
              <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-widest text-[var(--fg-subtle)]">
                Portföy
              </div>
            )}
            {PORTFOLIO_NAV.map(renderNavBtn)}
          </div>

          <div className="space-y-1">
            {!collapsed && (
              <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-widest text-[var(--fg-subtle)]">
                Piyasa
              </div>
            )}
            {GLOBAL_NAV.map(renderNavBtn)}
          </div>
        </nav>

        {/* Bottom-left symbolic Settings + local status */}
        <button
          type="button"
          onClick={toggleSidebar}
          title={collapsed ? "Paneli genişlet" : "Paneli daralt"}
          aria-label={collapsed ? "Paneli genişlet" : "Paneli daralt"}
          aria-expanded={!collapsed}
          className={cn(
            "mt-6 flex items-center gap-2.5 py-2 rounded-xl text-xs text-[var(--fg-muted)] hover:bg-[var(--surface-subtle)] hover:text-[var(--fg)] cursor-pointer",
            collapsed ? "justify-center" : "px-3"
          )}
        >
          {collapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
          {!collapsed && <span>Daralt</span>}
        </button>

        <div
          className={cn(
            "mt-2 pt-3.5 border-t border-[var(--border)] flex items-center gap-2",
            collapsed ? "flex-col" : "justify-between px-1"
          )}
        >
          <button
            type="button"
            onClick={() => onNav("settings")}
            title="Ayarlar (Stopaj, Zamanlama, Güvenlik)"
            aria-label="Ayarlar"
            className={cn(
              "p-2 rounded-xl transition-colors cursor-pointer",
              activeNav === "settings"
                ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                : "text-[var(--fg-muted)] hover:bg-[var(--surface-subtle)] hover:text-[var(--fg)]"
            )}
          >
            <Settings className="w-4 h-4" />
          </button>

          <div className="flex items-center gap-1.5">
            <span
              hidden={collapsed}
              className="font-mono text-[10px] px-2 py-0.5 rounded-md bg-[var(--surface-subtle)] text-[var(--fg-subtle)]"
              title="Yerel MCP Sunucu: /mcp · SQLite & DuckDB"
            >
              /mcp
            </span>
            {passwordEnabled && onLockVault && (
              <button
                type="button"
                onClick={onLockVault}
                className="p-2 rounded-xl text-[var(--fg-muted)] hover:bg-[var(--surface-subtle)] hover:text-[var(--fg)] transition-colors cursor-pointer"
                title="Kasayı kilitle ve şifrele"
                aria-label="Kasayı kilitle"
              >
                <Lock className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Clean Minimal Top Bar with Centered Wide Search */}
        <header className="sticky top-0 z-20 h-14 border-b border-[var(--border)] bg-[var(--surface)]/95 px-5 md:px-7 grid grid-cols-[1fr_auto] md:grid-cols-[1fr_minmax(340px,540px)_1fr] items-center gap-3">
          {/* Desktop left spacer to keep search bar optically centered */}
          <div className="hidden md:block" />

          {/* Prominent Centered Wide Quick Search Trigger */}
          <div className="w-full min-w-0">
            {onOpenCommandPalette && (
              <button
                type="button"
                onClick={onOpenCommandPalette}
                className="w-full inline-flex items-center gap-2.5 px-4 py-2 rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)]/75 text-xs text-[var(--fg-muted)] hover:text-[var(--fg)] hover:border-[var(--border-strong)] hover:bg-[var(--surface-subtle)] cursor-pointer transition-all justify-between"
                title="Hızlı arama (Ctrl+K)"
              >
                <span className="inline-flex items-center gap-2.5 truncate">
                  <Search className="w-3.5 h-3.5 shrink-0 text-[var(--fg-subtle)]" />
                  <span className="truncate">Fon, hisse, tahvil veya ISIN ara…</span>
                </span>
                <kbd className="hidden sm:inline text-[10px] px-1.5 py-0.5 rounded-md bg-[var(--surface)] border border-[var(--border)] font-mono text-[var(--fg-subtle)] shrink-0">
                  Ctrl K
                </kbd>
              </button>
            )}
          </div>

          {/* Harmonized Symbolic Right Controls */}
          <div className="flex items-center justify-end gap-1.5">
            {onOpenFundDetail && (
              <NotificationsPopover
                selectedPortfolio={selectedPortfolio}
                onOpenFundDetail={onOpenFundDetail}
              />
            )}

            {/* Live Activity / Background Workers Icon Button (No noisy counts!) */}
            <button
              type="button"
              onClick={onOpenActivity}
              className="relative btn-ghost p-2"
              title={statusTitle}
              aria-label="Veri Akışı ve Sistem Durumu"
            >
              <Activity
                className={cn(
                  "w-4 h-4",
                  isBusy || enricherActive
                    ? "text-[var(--accent)]"
                    : needsAttention
                      ? "text-[var(--warn)]"
                      : "text-[var(--fg-muted)]"
                )}
              />
              <span
                className={cn(
                  "absolute top-1.5 right-1.5 w-2 h-2 rounded-full ring-2 ring-[var(--surface)]",
                  isBusy || enricherActive
                    ? "bg-[var(--accent)] animate-pulse"
                    : needsAttention
                      ? "bg-[var(--warn)]"
                      : "bg-[var(--positive)]"
                )}
              />
            </button>

            <button
              type="button"
              onClick={onTogglePrivacy}
              className="btn-ghost p-2"
              title={privacyMode ? "Tutarları göster" : "Tutarları gizle"}
              aria-label="Gizlilik modu"
            >
              {privacyMode ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>

            <button
              type="button"
              onClick={onToggleDark}
              className="btn-ghost p-2"
              title={dark ? "Açık tema" : "Koyu tema"}
              aria-label="Tema değiştir"
            >
              {dark ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>
        </header>

        {/* Mobile nav */}
        <nav className="md:hidden flex overflow-x-auto gap-1 px-4 py-2 border-b border-[var(--border)] bg-[var(--surface)]">
          {[...ALL_NAV, { key: "settings" as NavKey, label: "Ayarlar", icon: Settings }].map(
            ({ key, label }) => (
              <button
                key={key}
                type="button"
                onClick={() => onNav(key)}
                className={cn(
                  "shrink-0 px-3 py-1.5 rounded-xl text-xs font-medium",
                  activeNav === key
                    ? "bg-[var(--accent-soft)] text-[var(--accent)] font-semibold"
                    : "text-[var(--fg-muted)]"
                )}
              >
                {label}
              </button>
            )
          )}
        </nav>

        {/* Content */}
        <main className="flex-1 p-5 md:p-7 max-w-[1440px] w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
