import { qs, req } from "./client";
import type {
  AlertsResponse,
  BenchmarkComparison,
  BenchmarkPoint,
  CsvImportResult,
  IpsResponse,
  IpsRule,
  JournalEntry,
  Portfolio,
  PortfolioScorecard,
  PortfolioSummary,
  TaxOverride,
  TaxRule,
  Transaction,
  WatchlistResponse,
  XrayResponse,
} from "../types";

export const portfolioApi = {
  listPortfolios: () => req<{ portfolios: Portfolio[]; count: number }>("/api/v1/portfolios"),

  createPortfolio: (payload: { name: string; currency?: string; description?: string }) =>
    req<Portfolio>("/api/v1/portfolios", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  updatePortfolio: (
    portfolioId: number,
    payload: { name?: string; description?: string; currency?: string }
  ) =>
    req<Portfolio>(`/api/v1/portfolios/${portfolioId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getSummary: (portfolio: string | null, fetchLive = false) =>
    req<PortfolioSummary>(
      `/api/v1/summary${qs({ portfolio, fetch_live: fetchLive, include_lots: true })}`
    ),

  getBenchmarks: (
    portfolio: string | null,
    opts?: { start_date?: string; end_date?: string; refresh?: boolean; fetch_live?: boolean }
  ) =>
    req<BenchmarkComparison>(
      `/api/v1/benchmarks${qs({
        portfolio,
        start_date: opts?.start_date,
        end_date: opts?.end_date,
        refresh: opts?.refresh ?? false,
        fetch_live: opts?.fetch_live ?? false,
      })}`
    ),

  getBenchmarkSeries: (startDate: string, endDate: string) =>
    req<Record<string, BenchmarkPoint[]>>(
      `/api/v1/benchmarks/series${qs({ start_date: startDate, end_date: endDate })}`
    ),

  getXray: (portfolio: string | null, fetchLive = false) =>
    req<XrayResponse>(`/api/v1/xray${qs({ portfolio, fetch_live: fetchLive })}`),

  getPortfolioScorecard: (portfolio: string | null, mode: "gross" | "net" = "net") =>
    req<PortfolioScorecard>(`/api/v1/portfolio/scorecard${qs({ portfolio, mode })}`),

  listTransactions: (portfolio: string | null, fundCode?: string) =>
    req<{ transactions: Transaction[]; count: number }>(
      `/api/v1/transactions${qs({ portfolio, fund_code: fundCode })}`
    ),

  addTransaction: (payload: {
    portfolio: string;
    fund_code: string;
    tx_type: "BUY" | "SELL";
    tx_date: string;
    units: number;
    unit_price: number;
    fee_tl?: number;
    tax_rate_override?: number | null;
    notes?: string;
  }) =>
    req<Transaction>("/api/v1/transactions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  deleteTransaction: (txId: number) =>
    req<{ tx_id: number; removed: boolean }>(`/api/v1/transactions/${txId}`, {
      method: "DELETE",
    }),

  clearTransactions: (portfolio: string | null) =>
    req<{ portfolio: string; deleted: number }>(`/api/v1/transactions${qs({ portfolio })}`, {
      method: "DELETE",
    }),

  importCsv: (payload: {
    csv_text: string;
    default_portfolio: string;
    dry_run: boolean;
    dedupe?: boolean;
  }) =>
    req<CsvImportResult>("/api/v1/transactions/import-csv", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  exportCsvUrl: (portfolio: string | null) =>
    `/api/v1/transactions/export-csv${qs({ portfolio })}`,

  getWatchlist: () => req<WatchlistResponse>("/api/v1/watchlist"),

  addWatchlist: (fundCode: string, notes = "") =>
    req<{ fund_code: string; notes: string; added_at: string }>("/api/v1/watchlist", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fund_code: fundCode, notes }),
    }),

  removeWatchlist: (fundCode: string) =>
    req<{ fund_code: string; removed: boolean }>(
      `/api/v1/watchlist/${encodeURIComponent(fundCode.trim().toUpperCase())}`,
      { method: "DELETE" }
    ),

  getTax: (portfolio: string | null) =>
    req<{ rules: TaxRule[]; overrides: TaxOverride[] }>(`/api/v1/tax${qs({ portfolio })}`),

  setTaxOverride: (payload: {
    fund_code: string;
    tax_rate_pct: number | null;
    portfolio?: string | null;
    reason?: string;
  }) =>
    req<Record<string, unknown>>("/api/v1/tax/override", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getIps: (portfolio: string | null, fetchLive = false) =>
    req<IpsResponse>(`/api/v1/ips${qs({ portfolio, fetch_live: fetchLive })}`),

  upsertIps: (payload: {
    portfolio: string;
    rule_type: string;
    target_key?: string;
    min_pct?: number | null;
    target_pct?: number | null;
    max_pct?: number | null;
    notes?: string;
  }) =>
    req<{ portfolio: string; rule: IpsRule }>("/api/v1/ips", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  deleteIps: (ruleId: number) =>
    req<{ rule_id: number; removed: boolean }>(`/api/v1/ips/${ruleId}`, {
      method: "DELETE",
    }),

  listJournal: (portfolio: string | null) =>
    req<{ entries: JournalEntry[]; count: number }>(`/api/v1/journal${qs({ portfolio })}`),

  addJournal: (payload: {
    portfolio?: string | null;
    title: string;
    fund_code?: string;
    decision_type?: string;
    rationale?: string;
    expected_review_date?: string;
  }) =>
    req<{ entry: JournalEntry }>("/api/v1/journal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  updateJournalOutcome: (entryId: number, outcomeNotes: string) =>
    req<{ entry: JournalEntry; updated: boolean }>(`/api/v1/journal/${entryId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ outcome_notes: outcomeNotes }),
    }),

  markAlertsSeen: (ids: string[]) =>
    req<{ seen_ids: string[] }>("/api/v1/alerts/seen", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ids }),
    }),

  getAlerts: (portfolio: string | null, daysBack = 45, fetchLive = false) =>
    req<AlertsResponse>(
      `/api/v1/alerts${qs({ portfolio, days_back: daysBack, fetch_live: fetchLive })}`
    ),
};
