import { useEffect, useRef, useState } from "react";
import { Briefcase, Check, ChevronDown, Plus, SlidersHorizontal } from "lucide-react";
import type { Portfolio } from "../../lib/api";
import { cn } from "../../lib/format";

interface PortfolioScopeControlsProps {
  portfolios: Portfolio[];
  selectedPortfolio: string | null;
  onSelectPortfolio: (name: string | null) => void;
  onCreatePortfolio: (name: string, description: string) => Promise<void>;
  onOpenPortfolioSettings?: () => void;
  ipsBreaches?: number;
  mode?: "gross" | "net";
  onModeChange?: (m: "gross" | "net") => void;
}

/** Portfolio scope selector, Limits button, and Net/Brüt toggle — lives directly on portfolio screens. */
export function PortfolioScopeControls({
  portfolios,
  selectedPortfolio,
  onSelectPortfolio,
  onCreatePortfolio,
  onOpenPortfolioSettings,
  ipsBreaches = 0,
  mode,
  onModeChange,
}: PortfolioScopeControlsProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [showNewPf, setShowNewPf] = useState(false);
  const [newPfName, setNewPfName] = useState("");
  const [newPfDesc, setNewPfDesc] = useState("");
  const [creating, setCreating] = useState(false);
  const [createErr, setCreateErr] = useState<string | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setMenuOpen(false);
    };
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onEsc);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onEsc);
    };
  }, [menuOpen]);

  useEffect(() => {
    if (!showNewPf) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setShowNewPf(false);
    };
    window.addEventListener("keydown", onEsc);
    return () => window.removeEventListener("keydown", onEsc);
  }, [showNewPf]);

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

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        {/* Portfolio Switcher Dropdown */}
        <div className="relative" ref={menuRef}>
          <button
            type="button"
            onClick={() => setMenuOpen((o) => !o)}
            aria-label="Portföy seç"
            aria-expanded={menuOpen}
            className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)]/75 hover:bg-[var(--surface-subtle)] hover:border-[var(--border-strong)] text-xs font-semibold text-[var(--fg)] transition-all cursor-pointer min-w-[165px] justify-between"
          >
            <span className="inline-flex items-center gap-2 truncate">
              <span className="w-5 h-5 rounded-md bg-sky-500/15 text-sky-500 flex items-center justify-center shrink-0">
                <Briefcase className="w-3 h-3" />
              </span>
              <span className="truncate">{selectedPortfolio ?? "Tüm Portföyler"}</span>
            </span>
            <ChevronDown
              className={cn(
                "w-3.5 h-3.5 text-[var(--fg-subtle)] transition-transform shrink-0",
                menuOpen && "rotate-180"
              )}
            />
          </button>

          {menuOpen && (
            <div className="absolute left-0 mt-2 w-64 rounded-2xl border border-[var(--border-strong)] bg-[var(--surface-elevated)] shadow-2xl p-1.5 z-40">
              <div className="px-2.5 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
                Portföy Kapsamı
              </div>
              <button
                type="button"
                onClick={() => {
                  onSelectPortfolio(null);
                  setMenuOpen(false);
                }}
                className={cn(
                  "w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs font-medium cursor-pointer transition-colors",
                  selectedPortfolio === null
                    ? "bg-[var(--accent-soft)] text-[var(--accent)] font-semibold"
                    : "text-[var(--fg)] hover:bg-[var(--surface-subtle)]"
                )}
              >
                <span>Tüm Portföyler</span>
                {selectedPortfolio === null && <Check className="w-3.5 h-3.5" />}
              </button>

              {portfolios.length > 0 && <div className="my-1 border-t border-[var(--border)]" />}

              <div className="max-h-56 overflow-y-auto space-y-0.5">
                {portfolios.map((pf) => {
                  const active = selectedPortfolio === pf.name;
                  return (
                    <button
                      key={pf.id}
                      type="button"
                      onClick={() => {
                        onSelectPortfolio(pf.name);
                        setMenuOpen(false);
                      }}
                      className={cn(
                        "w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-xl text-xs cursor-pointer transition-colors text-left",
                        active
                          ? "bg-[var(--accent-soft)] text-[var(--accent)] font-semibold"
                          : "text-[var(--fg)] hover:bg-[var(--surface-subtle)]"
                      )}
                    >
                      <div className="min-w-0">
                        <div className="truncate font-medium">{pf.name}</div>
                        {pf.description && (
                          <div className="text-[10.5px] text-[var(--fg-subtle)] truncate">
                            {pf.description}
                          </div>
                        )}
                      </div>
                      {active && <Check className="w-3.5 h-3.5 shrink-0" />}
                    </button>
                  );
                })}
              </div>

              <div className="mt-1 pt-1 border-t border-[var(--border)]">
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    setShowNewPf(true);
                  }}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-xl text-xs font-medium text-[var(--accent)] hover:bg-[var(--accent-soft)] cursor-pointer transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Yeni Portföy Oluştur
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Portfolio Limits Button (when a specific portfolio is active) */}
        {selectedPortfolio && onOpenPortfolioSettings && (
          <button
            type="button"
            onClick={onOpenPortfolioSettings}
            className="btn-ghost py-1.5 px-2.5 text-xs"
            title="Seçili portföy ayarları ve limitleri"
          >
            <SlidersHorizontal className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Limitler</span>
            {ipsBreaches > 0 && (
              <span className="ml-0.5 px-1.5 py-0.2 rounded-full bg-rose-500/15 text-[var(--negative)] text-[10px] font-semibold">
                {ipsBreaches}
              </span>
            )}
          </button>
        )}

        {/* Net / Brüt Segmented Control */}
        {mode && onModeChange && (
          <div className="inline-flex seg-group">
            <button
              type="button"
              onClick={() => onModeChange("net")}
              className={cn("seg-btn px-2.5 text-xs", mode === "net" && "seg-btn-active")}
            >
              Net
            </button>
            <button
              type="button"
              onClick={() => onModeChange("gross")}
              className={cn("seg-btn px-2.5 text-xs", mode === "gross" && "seg-btn-active")}
            >
              Brüt
            </button>
          </div>
        )}
      </div>

      {/* Create Portfolio Modal */}
      {showNewPf && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4"
          onClick={() => setShowNewPf(false)}
        >
          <div className="card w-full max-w-md p-6 shadow-2xl" onClick={(e) => e.stopPropagation()}>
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
    </>
  );
}
