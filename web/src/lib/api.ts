export interface Portfolio {
  id: number;
  name: string;
  currency: string;
  description: string;
  is_archived: number;
  created_at: string;
}

export interface FifoLot {
  buy_date: string;
  holding_days?: number;
  units?: number;
  cost_price?: number;
  original_units?: number;
  remaining_units?: number;
  unit_cost?: number;
  cost_basis_tl: number;
  market_value_tl?: number;
  gross_pnl_tl?: number;
  tax_rate_pct: number;
  tax_source: string;
  estimated_tax_tl?: number;
  net_pnl_tl?: number;
}

export interface Position {
  fund_code: string;
  title?: string;
  tax_class?: string;
  open_units: number;
  avg_cost_price: number;
  cost_basis_tl: number;
  current_price?: number | null;
  price_available?: boolean;
  weighted_avg_holding_days?: number;
  market_value_tl: number;
  weight_pct: number;
  unrealized_gross_pnl_tl: number;
  unrealized_gross_return_pct?: number;
  estimated_tax_tl: number;
  unrealized_net_pnl_tl: number;
  unrealized_net_return_pct?: number;
  realized_gross_pnl_tl: number;
  realized_tax_tl: number;
  realized_net_pnl_tl: number;
  total_fees_tl: number;
  total_net_pnl_tl: number;
  open_lots?: FifoLot[];
  realized_events?: Array<Record<string, unknown>>;
}

export interface PortfolioSummary {
  portfolio: string;
  portfolio_id: number;
  as_of_date: string;
  total_cost_basis_tl: number;
  total_market_value_tl: number;
  net_cash_invested_tl?: number;
  unrealized_gross_pnl_tl: number;
  unrealized_gross_return_pct: number;
  estimated_tax_tl: number;
  unrealized_net_pnl_tl: number;
  unrealized_net_return_pct: number;
  realized_gross_pnl_tl: number;
  realized_tax_tl: number;
  realized_net_pnl_tl: number;
  total_fees_tl: number;
  total_gross_pnl_tl?: number;
  total_net_pnl_tl: number;
  xirr_gross_pct: number | null;
  xirr_net_pct?: number | null;
  open_positions_count?: number;
  closed_positions_count?: number;
  missing_price_funds?: string[];
  positions: Position[];
}

export interface BenchmarkMetric {
  available: boolean;
  start_date?: string;
  start_value?: number;
  end_date?: string;
  end_value?: number;
  return_pct: number | null;
  excess_gross_pct?: number;
  excess_net_pct?: number;
  relative_gross_pct?: number;
  relative_net_pct?: number;
}

export interface BenchmarkPoint {
  date: string;
  index: number;
  raw?: number;
}

export interface PortfolioSeriesPoint {
  date: string;
  value_tl: number;
  index: number;
  drawdown_pct: number;
}

export interface BenchmarkComparison {
  error?: string;
  portfolio?: string;
  start_date: string;
  end_date: string;
  portfolio_gross_return_pct: number;
  portfolio_net_return_pct: number;
  twr_max_drawdown_pct?: number;
  twr_annualized_volatility_pct?: number;
  real_gross_return_pct?: number;
  real_net_return_pct?: number;
  usd_based_return_pct?: number;
  eur_based_return_pct?: number;
  gold_based_return_pct?: number;
  benchmarks: Record<string, BenchmarkMetric>;
  portfolio_series?: PortfolioSeriesPoint[];
  benchmark_series?: Record<string, BenchmarkPoint[]>;
}

export interface Transaction {
  id: number;
  portfolio_id: number;
  portfolio_name?: string;
  fund_code: string;
  tx_type: "BUY" | "SELL";
  tx_date: string;
  units: number;
  unit_price: number;
  amount_tl: number;
  fee_tl: number;
  tax_rate_override: number | null;
  notes: string;
  external_ref: string | null;
  created_at: string;
}

export interface XrayInstrument {
  canonical_id: string;
  isin?: string | null;
  ticker?: string | null;
  name?: string;
  raw_name?: string;
  asset_class?: string;
  effective_weight_pct: number;
  held_by?: Record<string, number>;
}

export interface XrayPair {
  fund_a: string;
  fund_b: string;
  overlap_pct: number;
  shared_count?: number;
  common_count?: number;
  top_shared?: Array<Record<string, unknown>>;
}

export interface XrayResponse {
  portfolio: string;
  total_market_value_tl?: number;
  holdings_covered_pct?: number;
  fund_weights_pct?: Record<string, number>;
  overlap_matrix?: Record<string, Record<string, number>>;
  top_instruments: XrayInstrument[];
  asset_class_exposure?: Record<string, number>;
  founder_concentration?: Record<string, number>;
  pairs: XrayPair[];
  cost_analysis?: {
    weighted_management_fee_pct?: number | null;
    weighted_realized_ter_pct?: number | null;
    estimated_annual_cost_tl?: number | null;
    annual_fee_est_tl?: number | null;
  };
}

export interface TaxRule {
  id: number;
  rule_code: string;
  fund_class: string;
  effective_from: string;
  effective_to: string | null;
  rate_pct: number;
  notes: string;
}

export interface TaxOverride {
  portfolio_id: number;
  fund_code: string;
  tax_rate_pct: number;
  reason: string;
  updated_at: string;
}

export interface IpsRule {
  id: number;
  portfolio_id: number;
  rule_type: string;
  target_key: string;
  min_pct: number | null;
  target_pct: number | null;
  max_pct: number | null;
  notes: string;
  updated_at: string;
}

export interface IpsCheck {
  rule_id?: number;
  rule_type: string;
  target_key: string;
  current_pct?: number | null;
  actual_pct?: number | null;
  min_pct: number | null;
  target_pct: number | null;
  max_pct: number | null;
  status: string;
  rebalance_tl?: number | null;
  notes?: string;
  message?: string;
}

export interface IpsResponse {
  portfolio: string | null;
  rules: IpsRule[];
  compliance: {
    all_compliant: boolean;
    breaches: number;
    checks: IpsCheck[];
  } | null;
}

export interface JournalEntry {
  id: number;
  portfolio_id: number | null;
  entry_date: string;
  fund_code: string | null;
  decision_type: string;
  title: string;
  rationale: string;
  expected_review_date: string | null;
  outcome_notes: string;
  created_at: string;
}

export interface CsvPreviewRow {
  portfolio: string;
  date: string;
  fund_code: string;
  type: string;
  units: number;
  price: number;
  fee_tl?: number;
  notes?: string;
}

export interface CsvImportResult {
  dry_run: boolean;
  imported: number;
  skipped_duplicates: number;
  total_rows?: number;
  funds?: string[];
  errors: string[];
  preview?: CsvPreviewRow[];
}

export interface AlertsResponse {
  funds: string[];
  expected: Array<{
    fund_code?: string;
    subject?: string;
    start_date?: string;
    end_date?: string;
    year?: string;
    period?: string;
    [k: string]: unknown;
  }>;
  recent_important: Array<{
    fund_code?: string;
    publish_datetime?: string;
    title?: string;
    subject?: string;
    summary?: string;
    url?: string;
    [k: string]: unknown;
  }>;
}

export interface HydrationReadiness {
  has_transactions: boolean;
  earliest_tx_date: string | null;
  open_funds_count: number;
  closed_funds_count: number;
  open_prices_ready: number;
  open_prices_missing: string[];
  open_profiles_ready: number;
  open_profiles_missing: string[];
  benchmarks_ready: number;
  benchmarks_total: number;
  benchmarks_earliest: string | null;
  history_earliest_date: string | null;
  history_latest_date: string | null;
  history_coverage_pct: number;
  is_valuation_ready: boolean;
  is_history_complete: boolean;
  sync_running: boolean;
  sync_phase: string;
  sync_scope: string | null;
}

export interface HydrationStatus {
  running: boolean;
  stage: string;
  stage_label: string;
  current_item: string | null;
  completed_steps: number;
  total_steps: number;
  started_at: string | null;
  finished_at: string | null;
  last_error: string | null;
  readiness: HydrationReadiness;
}

export interface ActivityLogEntry {
  time: string;
  date: string;
  level: string;
  source: string;
  message: string;
}

export interface DataSourceInfo {
  key: string;
  name: string;
  origin: string;
  rows: number;
  extra: string;
  range: string;
  storage: string;
}

export interface TelemetryStorage {
  market_db_bytes: number;
  market_db_mb: number;
  portfolio_db_bytes: number;
  portfolio_db_kb: number;
  attachments_files: number;
  attachments_mb: number;
  total_db_mb: number;
  market_price_rows: number;
  market_distinct_funds: number;
  market_distinct_days: number;
  market_date_min: string | null;
  market_date_max: string | null;
  market_catalog_funds: number;
  market_allocation_rows: number;
  market_profile_count: number;
  market_holdings_count: number;
  portfolio_tx_count: number;
  portfolio_benchmark_rows: number;
}

export interface TelemetryTarget {
  key: string;
  title: string;
  source: string;
  target_desc: string;
  completed: number;
  target: number;
  remaining: number;
  unit: string;
  progress_pct: number;
  eta_seconds: number;
  status: "done" | "running" | "pending";
  detail: string;
}

export interface TelemetryLimiter {
  name?: string;
  min_interval?: number;
  cooldown_remaining_s?: number;
  waiting_high?: number;
  waiting_low?: number;
  total_requests?: number;
  total_rate_limits?: number;
}

export interface TelemetryRuntime {
  uptime_seconds: number | null;
  hydration_elapsed_seconds: number | null;
  sync_running: boolean;
  sync_phase: string;
  sync_scope: string | null;
  cycles_completed: number;
  last_cycle_started_at: string | null;
  last_cycle_finished_at: string | null;
  last_error: string | null;
  tefas_limiter: TelemetryLimiter;
  kap_limiter: TelemetryLimiter;
}

export interface TelemetryOverview {
  storage: TelemetryStorage;
  targets: TelemetryTarget[];
  runtime: TelemetryRuntime;
}

export interface ActivityResponse {
  logs: ActivityLogEntry[];
  sources: DataSourceInfo[];
  hydration: HydrationStatus;
  telemetry?: TelemetryOverview;
}

export interface CatalogFund {
  fund_code: string;
  title: string;
  fund_type: string;
  price: number | null;
  latest_date: string | null;
  portfolio_size: number | null;
  founder: string | null;
  management_fee_annual: number | null;
  risk_value: number | null;
}

export interface FundDatePrice {
  fund_code: string;
  requested_date: string;
  price_date: string | null;
  price: number | null;
  source: string;
}

export interface ScreenerFund {
  fund_code: string;
  title: string;
  fund_type: string;
  latest_price: number | null;
  latest_date: string | null;
  portfolio_size: number | null;
  person_count: number | null;
  founder: string | null;
  management_fee_annual: number | null;
  risk_value: number | null;
  is_equity_intensive: boolean | null;
  ret_1m: number | null;
  ret_3m: number | null;
  ret_6m: number | null;
  ret_ytd: number | null;
  ret_1y: number | null;
  ret_3y: number | null;
  volatility_1y: number | null;
  max_drawdown_1y: number | null;
}

export interface ScreenerResponse {
  items: ScreenerFund[];
  total: number;
  as_of_date: string;
  founders: string[];
  fund_types: string[];
}

export interface FundHistoryPoint {
  date: string;
  price: number;
  portfolio_size: number | null;
  person_count: number | null;
}

export interface FundHoldingsReport {
  fund_code?: string;
  report_date?: string | null;
  source_url?: string | null;
  parse_method?: string | null;
  sum_weight_pct?: number | null;
  confidence?: string;
  holdings?: Array<{
    canonical_id?: string;
    ticker?: string | null;
    raw_name?: string;
    name?: string;
    asset_class?: string;
    weight_pct?: number;
  }>;
}

export interface FundDetail {
  fund_code: string;
  title: string;
  fund_type: string;
  profile: Record<string, unknown>;
  metrics: {
    latest_date?: string | null;
    latest_price?: number | null;
    portfolio_size?: number | null;
    person_count?: number | null;
    ret_1m?: number | null;
    ret_3m?: number | null;
    ret_6m?: number | null;
    ret_ytd?: number | null;
    ret_1y?: number | null;
    ret_3y?: number | null;
    ret_5y?: number | null;
    volatility_1y?: number | null;
    max_drawdown_1y?: number | null;
    max_drawdown_all?: number | null;
  };
  history: FundHistoryPoint[];
  allocation_date: string | null;
  allocation: Record<string, number> | null;
  holdings_report: FundHoldingsReport | null;
  user_transactions: Transaction[];
}

export interface SystemStatus {
  service: string;
  version: string;
  portfolio_db: string;
  market_db: string;
  portfolio_count: number;
  transaction_count: number;
  latest_cpi: { date: string; value: number } | null;
  market_status: Record<string, unknown>;
  sync_status: Record<string, unknown>;
}

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data?.error) msg = String(data.error);
    } catch {
      // ignore non-json error body
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") {
      sp.set(k, String(v));
    }
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

export const api = {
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

  getXray: (portfolio: string | null, fetchLive = false) =>
    req<XrayResponse>(`/api/v1/xray${qs({ portfolio, fetch_live: fetchLive })}`),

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

  getAlerts: (portfolio: string | null, daysBack = 30) =>
    req<AlertsResponse>(`/api/v1/alerts${qs({ portfolio, days_back: daysBack })}`),

  getSystem: () => req<SystemStatus>("/api/v1/system"),

  getHydrationStatus: () => req<HydrationStatus>("/api/v1/hydration/status"),

  startHydration: (includeBackfill = true) =>
    req<HydrationStatus>("/api/v1/hydration/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ include_backfill: includeBackfill }),
    }),

  getActivity: (limit = 120) =>
    req<ActivityResponse>(`/api/v1/activity${qs({ limit })}`),

  searchFunds: (q = "", limit = 25) =>
    req<{ funds: CatalogFund[]; count: number }>(`/api/v1/funds/search${qs({ q, limit })}`),

  getFundPriceForDate: (fundCode: string, txDate: string, fetchLive = true) =>
    req<FundDatePrice>(
      `/api/v1/funds/${encodeURIComponent(fundCode.trim().toUpperCase())}/price${qs({
        date: txDate,
        fetch_live: fetchLive,
      })}`
    ),

  screenFunds: (params: {
    q?: string;
    fund_type?: string;
    founder?: string;
    sort_by?: string;
    sort_desc?: boolean;
    limit?: number;
    offset?: number;
  }) => req<ScreenerResponse>(`/api/v1/funds/screener${qs(params)}`),

  getFundDetail: (fundCode: string, fetchLive = true) =>
    req<FundDetail>(
      `/api/v1/funds/${encodeURIComponent(fundCode.trim().toUpperCase())}/detail${qs({
        fetch_live: fetchLive,
      })}`
    ),

  getFundHoldings: (fundCode: string, fetchLive = true) =>
    req<FundHoldingsReport>(
      `/api/v1/funds/${encodeURIComponent(fundCode.trim().toUpperCase())}/holdings${qs({
        fetch_live: fetchLive,
      })}`
    ),

  getBenchmarkSeries: (startDate: string, endDate: string) =>
    req<Record<string, BenchmarkPoint[]>>(
      `/api/v1/benchmarks/series${qs({ start_date: startDate, end_date: endDate })}`
    ),

  triggerSync: (mode: "tail" | "watchlist" | "backfill" | "all" = "tail") =>
    req<Record<string, unknown>>("/api/sync/trigger", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode, background: true }),
    }),

  exportMarketZip: async () => {
    const res = await fetch("/api/v1/market/export", { method: "POST" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.blob();
  },

  importMarketZip: async (file: File, mode: "merge" | "replace" = "merge") => {
    const buf = await file.arrayBuffer();
    const res = await fetch(`/api/v1/market/import?mode=${mode}`, {
      method: "POST",
      headers: { "Content-Type": "application/zip" },
      body: buf,
    });
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try {
        const j = await res.json();
        if (j?.error) msg = String(j.error);
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    return res.json() as Promise<Record<string, unknown>>;
  },
};
