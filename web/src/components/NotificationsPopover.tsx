import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Bell,
  CalendarClock,
  CheckCheck,
  ExternalLink,
  FileText,
  RefreshCw,
} from "lucide-react";
import { api, type AlertsResponse, type NotificationAlertItem } from "../lib/api";
import { cn, formatDate } from "../lib/format";

const SEEN_STORAGE_KEY = "fonekstra_seen_alerts_v1";

function loadSeenIds(): Set<string> {
  try {
    const raw = localStorage.getItem(SEEN_STORAGE_KEY);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) return new Set(parsed.map((x) => String(x)));
  } catch {
    // ignore storage errors
  }
  return new Set();
}

function saveSeenIds(ids: Set<string>): void {
  try {
    const trimmed = Array.from(ids).slice(-400);
    localStorage.setItem(SEEN_STORAGE_KEY, JSON.stringify(trimmed));
  } catch {
    // ignore storage errors
  }
}

export function categoryBadgeClass(category?: string): string {
  switch (category) {
    case "pdr":
      return "bg-teal-500/14 text-teal-600 dark:text-teal-300 border-teal-500/25";
    case "prospectus_fee":
      return "bg-amber-500/14 text-amber-700 dark:text-amber-300 border-amber-500/25";
    case "special_event":
      return "bg-rose-500/14 text-rose-600 dark:text-rose-300 border-rose-500/25";
    case "performance_dividend":
      return "bg-indigo-500/14 text-indigo-600 dark:text-indigo-300 border-indigo-500/25";
    default:
      return "bg-[var(--surface-subtle)] text-[var(--fg-muted)] border-[var(--border)]";
  }
}

interface NotificationsPopoverProps {
  selectedPortfolio: string | null;
  onOpenFundDetail: (fundCode: string) => void;
}

export function NotificationsPopover({
  selectedPortfolio,
  onOpenFundDetail,
}: NotificationsPopoverProps) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<"important" | "expected">("important");
  const [scopeFilter, setScopeFilter] = useState<"all" | "portfolio" | "watchlist">("all");
  const [data, setData] = useState<AlertsResponse | null>(null);
  const [loadingLive, setLoadingLive] = useState(false);
  const [seenIds, setSeenIds] = useState<Set<string>>(() => loadSeenIds());
  const containerRef = useRef<HTMLDivElement | null>(null);

  const fetchAlerts = useCallback(
    async (live = false) => {
      if (live) setLoadingLive(true);
      try {
        const res = await api.getAlerts(selectedPortfolio, 45, live);
        setData(res);
        // Sunucudaki okundu kayıtlarını al; yalnızca bu tarayıcıda kalanları sunucuya taşı.
        const stored = new Set(res.seen_ids ?? []);
        const local = loadSeenIds();
        const unsynced = [...local].filter((id) => !stored.has(id));
        if (unsynced.length > 0) void api.markAlertsSeen(unsynced).catch(() => {});
        setSeenIds((prev) => new Set([...prev, ...stored]));
      } catch {
        // silent fail for background poll
      } finally {
        if (live) setLoadingLive(false);
      }
    },
    [selectedPortfolio]
  );

  // Instant local-first load + gentle 60s refresh as background enricher pulls KAP disclosures
  useEffect(() => {
    void fetchAlerts(false);
    const id = window.setInterval(() => {
      void fetchAlerts(false);
    }, 60_000);
    return () => window.clearInterval(id);
  }, [fetchAlerts]);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onEsc);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onEsc);
    };
  }, [open]);

  const items = useMemo(() => data?.recent_important ?? [], [data]);
  const expected = useMemo(() => data?.expected ?? [], [data]);

  const unreadCount = useMemo(
    () => items.filter((it) => !seenIds.has(it.id)).length,
    [items, seenIds]
  );

  const filteredItems = useMemo(() => {
    if (scopeFilter === "all") return items;
    return items.filter((it) => it.scope === scopeFilter);
  }, [items, scopeFilter]);

  const markSeen = useCallback((ids: string[]) => {
    if (ids.length === 0) return;
    setSeenIds((prev) => {
      if (ids.every((id) => prev.has(id))) return prev;
      const next = new Set([...prev, ...ids]);
      saveSeenIds(next);
      return next;
    });
    void api.markAlertsSeen(ids).catch(() => {});
  }, []);

  const markRead = (id: string) => markSeen([id]);
  const markAllRead = () => markSeen(items.map((it) => it.id));

  // Pencere kapandığında, listede gösterilen bildirimler okunmuş sayılır.
  const shownRef = useRef<string[]>([]);
  useEffect(() => {
    if (open) {
      if (tab === "important") {
        const ids = filteredItems.map((it) => it.id);
        shownRef.current = [...new Set([...shownRef.current, ...ids])];
        // Hemen kaydet: pencere açıkken uygulama kapansa da okunmuş kalsın.
        const fresh = ids.filter((id) => !seenIds.has(id));
        if (fresh.length > 0) void api.markAlertsSeen(fresh).catch(() => {});
      }
      return;
    }
    const shown = shownRef.current;
    shownRef.current = [];
    markSeen(shown.filter((id) => !seenIds.has(id)));
  }, [open, tab, filteredItems, markSeen, seenIds]);

  const handleOpenItem = (it: NotificationAlertItem) => {
    markRead(it.id);
    setOpen(false);
    if (it.fund_code) onOpenFundDetail(it.fund_code);
  };

  return (
    <div className="relative" ref={containerRef}>
      <button
        type="button"
        onClick={() => {
          setOpen((o) => {
            if (!o) void fetchAlerts(false);
            return !o;
          });
        }}
        className={cn(
          "relative btn-ghost py-1.5 px-2",
          open && "bg-[var(--surface-subtle)] border-[var(--border-strong)]"
        )}
        title={
          unreadCount > 0
            ? `${unreadCount} okunmamış önemli KAP bildirimi`
            : "KAP Bildirimleri (Portföy & Takip)"
        }
        aria-label="KAP Bildirimleri"
        aria-expanded={open}
      >
        <Bell className="w-4 h-4" />
        {unreadCount > 0 && (
          <span className="absolute -top-1 -right-1 min-w-[17px] h-[17px] px-1 rounded-full bg-rose-500 text-white text-[10px] font-bold leading-none flex items-center justify-center shadow-xs tabular-nums">
            {unreadCount > 9 ? "9+" : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-[420px] max-w-[92vw] rounded-2xl border border-[var(--border-strong)] bg-[var(--surface-elevated)] shadow-2xl z-50 overflow-hidden">
          {/* Header */}
          <div className="px-4 py-3 border-b border-[var(--border)] flex items-center justify-between gap-2">
            <div>
              <div className="text-sm font-semibold tracking-tight flex items-center gap-2">
                <span>KAP Bildirimleri</span>
                {unreadCount > 0 && (
                  <span className="text-[10.5px] font-semibold px-1.5 py-0.5 rounded-full bg-rose-500/15 text-[var(--negative)] tabular-nums">
                    {unreadCount} yeni
                  </span>
                )}
              </div>
              <div className="text-[11px] text-[var(--fg-muted)]">
                Portföy & izleme listendeki önemli gelişmeler
              </div>
            </div>
            <div className="flex items-center gap-1">
              {unreadCount > 0 && (
                <button
                  type="button"
                  onClick={markAllRead}
                  className="btn-ghost py-1 px-2 text-[11px]"
                  title="Tümünü okundu işaretle"
                >
                  <CheckCheck className="w-3.5 h-3.5" />
                </button>
              )}
              <button
                type="button"
                onClick={() => void fetchAlerts(true)}
                disabled={loadingLive}
                className="btn-ghost py-1 px-2 text-[11px]"
                title="KAP'tan şimdi kontrol et"
              >
                <RefreshCw className={cn("w-3.5 h-3.5", loadingLive && "animate-spin")} />
              </button>
            </div>
          </div>

          {/* Tabs + Scope Filter */}
          <div className="px-4 py-2 border-b border-[var(--border)] bg-[var(--surface-subtle)]/40 flex flex-wrap items-center justify-between gap-2">
            <div className="seg-group">
              <button
                type="button"
                onClick={() => setTab("important")}
                className={cn("seg-btn px-2.5 text-[11px]", tab === "important" && "seg-btn-active")}
              >
                Önemli ({items.length})
              </button>
              <button
                type="button"
                onClick={() => setTab("expected")}
                className={cn("seg-btn px-2.5 text-[11px]", tab === "expected" && "seg-btn-active")}
              >
                Takvim ({expected.length})
              </button>
            </div>

            {tab === "important" && (
              <div className="flex items-center gap-1 text-[10.5px]">
                {(
                  [
                    ["all", "Tümü"],
                    ["portfolio", "Portföy"],
                    ["watchlist", "Takip"],
                  ] as const
                ).map(([k, lbl]) => (
                  <button
                    key={k}
                    type="button"
                    onClick={() => setScopeFilter(k)}
                    className={cn(
                      "px-2 py-0.5 rounded-full transition-colors cursor-pointer",
                      scopeFilter === k
                        ? "bg-[var(--accent-soft)] text-[var(--accent)] font-semibold"
                        : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
                    )}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Body */}
          <div className="max-h-[420px] overflow-y-auto divide-y divide-[var(--border)]">
            {tab === "important" ? (
              filteredItems.length === 0 ? (
                <div className="px-5 py-9 text-center space-y-2.5">
                  <FileText className="w-6 h-6 mx-auto text-[var(--fg-subtle)] opacity-70" />
                  <div className="text-xs text-[var(--fg-muted)]">
                    Son 45 günde kayıtlı önemli KAP bildirimi bulunmuyor.
                  </div>
                  <button
                    type="button"
                    onClick={() => void fetchAlerts(true)}
                    disabled={loadingLive}
                    className="btn-ghost py-1.5 px-3 text-xs"
                  >
                    <RefreshCw className={cn("w-3.5 h-3.5", loadingLive && "animate-spin")} />
                    {loadingLive ? "KAP taranıyor…" : "KAP'tan Şimdi Kontrol Et"}
                  </button>
                </div>
              ) : (
                filteredItems.map((it) => {
                  const isUnread = !seenIds.has(it.id);
                  return (
                    <div
                      key={it.id}
                      onClick={() => handleOpenItem(it)}
                      className={cn(
                        "px-4 py-3 hover:bg-[var(--surface-hover)]/75 transition-colors cursor-pointer space-y-1.5",
                        isUnread && "bg-[var(--accent-soft)]/25"
                      )}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          {isUnread && (
                            <span
                              className="w-1.5 h-1.5 rounded-full bg-[var(--accent)] shrink-0"
                              aria-label="Okunmadı"
                            />
                          )}
                          <span className="font-mono text-xs font-bold text-[var(--fg)]">
                            {it.fund_code}
                          </span>
                          <span
                            className={cn(
                              "text-[10px] font-semibold px-1.5 py-0.5 rounded-full border",
                              categoryBadgeClass(it.category)
                            )}
                          >
                            {it.category_label ?? "KAP"}
                          </span>
                          {it.scope === "watchlist" && (
                            <span className="text-[9.5px] px-1.5 py-0.5 rounded-full bg-amber-500/12 text-amber-600 dark:text-amber-300 font-medium">
                              Takip
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <span className="text-[10.5px] text-[var(--fg-subtle)] tabular-nums">
                            {formatDate(it.publish_datetime?.slice(0, 10) ?? null)}
                          </span>
                          {it.url && (
                            <a
                              href={it.url}
                              target="_blank"
                              rel="noreferrer"
                              onClick={(e) => {
                                e.stopPropagation();
                                markRead(it.id);
                              }}
                              className="p-0.5 text-[var(--fg-subtle)] hover:text-[var(--accent)]"
                              title="KAP'ta aç"
                            >
                              <ExternalLink className="w-3 h-3" />
                            </a>
                          )}
                        </div>
                      </div>

                      <div className="text-xs font-medium text-[var(--fg)] leading-snug">
                        {it.subject || it.title || "KAP Bildirimi"}
                      </div>
                      {it.summary && it.summary !== it.subject && (
                        <p className="text-[11px] text-[var(--fg-muted)] line-clamp-2 leading-relaxed">
                          {it.summary}
                        </p>
                      )}
                    </div>
                  );
                })
              )
            ) : expected.length === 0 ? (
              <div className="px-5 py-9 text-center space-y-2.5">
                <CalendarClock className="w-6 h-6 mx-auto text-[var(--fg-subtle)] opacity-70" />
                <div className="text-xs text-[var(--fg-muted)]">
                  Beklenen KAP bildirim takvimi henüz çekilmedi.
                </div>
                <button
                  type="button"
                  onClick={() => void fetchAlerts(true)}
                  disabled={loadingLive}
                  className="btn-ghost py-1.5 px-3 text-xs"
                >
                  <RefreshCw className={cn("w-3.5 h-3.5", loadingLive && "animate-spin")} />
                  {loadingLive ? "Takvim çekiliyor…" : "KAP Takvimini Getir"}
                </button>
              </div>
            ) : (
              expected.map((ex, i) => (
                <div
                  key={`${ex.fund_code ?? "f"}-${i}`}
                  onClick={() => {
                    if (ex.fund_code) {
                      setOpen(false);
                      onOpenFundDetail(String(ex.fund_code));
                    }
                  }}
                  className="px-4 py-3 hover:bg-[var(--surface-hover)]/75 transition-colors cursor-pointer space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-bold text-[var(--fg)]">
                      {ex.fund_code ?? "—"}
                    </span>
                    <span className="text-[10.5px] text-[var(--fg-subtle)] tabular-nums">
                      {ex.start_date && ex.end_date
                        ? `${ex.start_date} → ${ex.end_date}`
                        : ex.end_date ?? ex.year ?? ""}
                    </span>
                  </div>
                  <div className="text-xs text-[var(--fg)]">{ex.subject ?? "Planlanan Bildirim"}</div>
                  {ex.fund_name && (
                    <div className="text-[10.5px] text-[var(--fg-subtle)] truncate">
                      {ex.fund_name}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
