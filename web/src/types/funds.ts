import type { Transaction } from "./portfolio";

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

export interface CategoryCount {
  key: string;
  label: string;
  color: string;
  count: number;
}

export interface BenchmarkThresholds {
  CPI_TR: number | null;
  GOLD_TRY: number | null;
  USD_TRY: number | null;
  BIST100: number | null;
  counts: Record<string, number>;
}

export interface ScreenerSummary {
  total_active_funds: number;
  liquidated_funds: number;
  total_aum_tl: number;
  today_priced_count: number;
  scope_total: number;
  scope_today_count: number;
}

export interface ScreenerFund {
  fund_code: string;
  title: string;
  fund_type: string;
  category?: string;
  category_label?: string;
  latest_price: number | null;
  latest_date: string | null;
  first_date?: string | null;
  age_years?: number | null;
  is_liquidated?: boolean;
  has_today_price?: boolean;
  portfolio_size: number | null;
  person_count: number | null;
  founder: string | null;
  management_fee_annual: number | null;
  risk_value: number | null;
  risk_source?: "official" | "estimated" | "missing";
  tefas_status?: string | null;
  is_equity_intensive: boolean | null;
  is_participation?: boolean;
  is_free?: boolean;
  is_foreign?: boolean;
  is_index?: boolean;
  stopaj_bucket?: string;
  ret_1d?: number | null;
  ret_1w?: number | null;
  ret_1m: number | null;
  ret_3m: number | null;
  ret_6m: number | null;
  ret_ytd: number | null;
  ret_1y: number | null;
  ret_3y: number | null;
  ret_5y?: number | null;
  volatility_1y: number | null;
  max_drawdown_1y: number | null;
  sharpe_1y?: number | null;
  score?: number | null;
  beats?: Record<string, number | null>;
  sparkline_1y?: number[];
}

export interface ScreenerResponse {
  items: ScreenerFund[];
  total: number;
  as_of_date: string;
  scope?: string;
  founders: string[];
  fund_types: string[];
  summary?: ScreenerSummary;
  category_counts?: CategoryCount[];
  benchmark_thresholds?: BenchmarkThresholds;
}

export interface ScreenerParams {
  q?: string;
  scope?: string;
  fund_type?: string;
  category?: string;
  founder?: string;
  risk?: string;
  min_aum?: number;
  max_aum?: number;
  min_investors?: number;
  min_age_years?: number;
  stopaj?: string;
  participation?: boolean;
  free_fund?: boolean;
  foreign?: boolean;
  index_fund?: boolean;
  today_only?: boolean;
  tefas_status?: string;
  beat?: string;
  sort_by?: string;
  sort_desc?: boolean;
  limit?: number;
  offset?: number;
  include_sparkline?: boolean;
}

export interface NewFundItem {
  fund_code: string;
  title: string;
  fund_type: string;
  category: string;
  category_label: string;
  founder: string | null;
  first_date: string;
  latest_date: string;
  days_since_launch: number;
  latest_price: number | null;
  ret_since_launch: number | null;
  portfolio_size: number | null;
  person_count: number | null;
  risk_value: number | null;
  risk_source: string;
  stopaj_bucket: string;
  sparkline_1y: number[];
}

export interface NewFundsResponse {
  as_of_date: string;
  days: number;
  total: number;
  items: NewFundItem[];
}

export interface FundFlowItem {
  fund_code: string;
  title: string;
  fund_type: string;
  category: string;
  category_label: string;
  founder: string | null;
  aum_start_tl: number;
  aum_end_tl: number;
  net_flow_tl: number;
  flow_pct: number | null;
  investor_delta: number | null;
  person_count: number | null;
  risk_value: number | null;
  ret_1m: number | null;
}

export interface FundFlowsResponse {
  as_of_date: string;
  start_date: string;
  days: number;
  summary: {
    total_inflow_tl: number;
    total_outflow_tl: number;
    net_market_flow_tl: number;
    funds_analyzed: number;
  };
  items: FundFlowItem[];
  top_inflows: FundFlowItem[];
  top_outflows: FundFlowItem[];
}

export interface FounderSummary {
  founder: string;
  fund_count: number;
  total_aum_tl: number;
  total_investors: number;
  avg_ret_1y: number | null;
  avg_ret_1m: number | null;
  top_funds: Array<{ fund_code: string; title: string; portfolio_size: number | null }>;
}

export interface FoundersResponse {
  as_of_date: string;
  total_founders: number;
  items: FounderSummary[];
}

export interface FundCompareResponse {
  as_of_date: string;
  start_date: string;
  dates: string[];
  fund_codes: string[];
  funds: ScreenerFund[];
  series: Record<string, Array<{ date: string; index: number; price: number }>>;
  allocations: Record<string, Record<string, number> | null>;
  correlation_matrix: Record<string, Record<string, number | null>>;
  overlap_matrix: Record<string, Record<string, number | null>>;
}

export interface WatchlistItem {
  fund_code: string;
  notes: string;
  added_at: string;
  title: string;
  fund_type: string;
  category: string;
  category_label: string;
  founder: string | null;
  latest_price: number | null;
  latest_date: string | null;
  portfolio_size: number | null;
  risk_value: number | null;
  risk_source: string;
  ret_1d: number | null;
  ret_1m: number | null;
  ret_1y: number | null;
  sparkline_1y: number[];
}

export interface WatchlistResponse {
  items: WatchlistItem[];
  count: number;
  as_of_date?: string;
  summary: {
    gainers: number;
    losers: number;
    flat: number;
    avg_ret_1d: number;
  };
}

export interface FundHistoryPoint {
  date: string;
  price: number;
  portfolio_size: number | null;
  person_count: number | null;
}

export interface FundHoldingItem {
  canonical_id?: string;
  canonical_key?: string;
  isin?: string | null;
  ticker?: string | null;
  display_ticker?: string | null;
  display_name?: string | null;
  raw_name?: string;
  name?: string;
  asset_class?: string;
  security_type?: string | null;
  sector?: string | null;
  sector_tr?: string | null;
  exchange?: string | null;
  country?: string | null;
  currency?: string | null;
  coupon_pct?: number | null;
  maturity_date?: string | null;
  yahoo_symbol?: string | null;
  linked_fund_code?: string | null;
  resolved_source?: string | null;
  weight_pct?: number;
  prev_weight_pct?: number | null;
  delta_pct?: number | null;
  is_new?: boolean;
}

export interface InstrumentSearchItem {
  canonical_key: string;
  isin?: string | null;
  display_ticker: string;
  name: string;
  asset_class: string;
  security_type?: string | null;
  sector?: string | null;
  sector_tr?: string | null;
  exchange?: string | null;
  country?: string | null;
  currency?: string | null;
  coupon_pct?: number | null;
  maturity_date?: string | null;
  yahoo_symbol?: string | null;
  linked_fund_code?: string | null;
  fund_count: number;
  avg_weight_pct: number;
  max_weight_pct: number;
}

export interface InstrumentHolderFund {
  fund_code: string;
  title: string;
  portfolio_size: number | null;
  in_portfolio: boolean;
  report_date: string;
  weight_pct: number;
  prev_weight_pct: number | null;
  delta_pct: number | null;
  is_new: boolean;
}

export interface InstrumentChart {
  yahoo_symbol: string;
  currency?: string | null;
  latest_price: number;
  latest_date: string;
  ret_1m: number | null;
  ret_3m: number | null;
  ret_1y: number | null;
  points: Array<{ date: string; price: number }>;
}

export interface InstrumentDetail {
  canonical_key: string;
  isin?: string | null;
  yahoo_symbol?: string | null;
  display_ticker: string;
  name: string;
  asset_class: string;
  security_type?: string | null;
  sector?: string | null;
  sector_tr?: string | null;
  industry?: string | null;
  exchange?: string | null;
  country?: string | null;
  currency?: string | null;
  issuer?: string | null;
  coupon_pct?: number | null;
  rate_type?: string | null;
  ytm_pct?: number | null;
  maturity_date?: string | null;
  days_to_maturity?: number | null;
  linked_fund_code?: string | null;
  resolved_source?: string | null;
  fund_count: number;
  held_by_funds: InstrumentHolderFund[];
  ownership_trend: Array<{
    month: string;
    fund_count: number;
    avg_weight_pct: number;
    max_weight_pct: number;
  }>;
  chart?: InstrumentChart | null;
}

export interface ExitedHoldingItem {
  canonical_id: string;
  ticker?: string | null;
  name: string;
  asset_class: string;
  prev_weight_pct: number;
}

export interface FundHoldingsReport {
  report_id?: string;
  fund_code?: string;
  report_date?: string | null;
  source_url?: string | null;
  parse_method?: string | null;
  sum_weight_pct?: number | null;
  item_count?: number;
  confidence?: string;
  holdings?: FundHoldingItem[];
  exited_holdings?: ExitedHoldingItem[];
  exposure_breakdown?: FundExposureBreakdown | null;
}

export interface NamedAllocation {
  code: string;
  label: string;
  pct: number;
}

export interface AllocationHistoryPoint {
  month: string;
  date: string;
  buckets: Record<string, number>;
}

export interface ScoreBreakdown {
  score: number;
  excess_score: number;
  excess_weight: number;
  rar_score: number;
  rar_weight: number;
  dd_score: number;
  dd_weight: number;
  cat_median_ret_1y: number | null;
  excess_vs_cat_pp: number | null;
  strengths: string[];
  weaknesses: string[];
}

export interface BeatEntry {
  benchmark_ret_1y: number | null;
  fund_ret_1y: number | null;
  diff_pp: number | null;
  beat: boolean | null;
}

export interface FundScorecard {
  score: number | null;
  score_breakdown: ScoreBreakdown | null;
  category_rank: number | null;
  category_total: number;
  category_percentile: number | null;
  sharpe_1y: number | null;
  sortino_1y: number | null;
  positive_days_pct: number | null;
  best_month: { month: string; return_pct: number } | null;
  worst_month: { month: string; return_pct: number } | null;
  calendar_years: Array<{ year: number; return_pct: number; in_progress: boolean }>;
  beats: Record<string, BeatEntry>;
}

export interface MonthlyFlowPoint {
  month: string;
  net_flow_tl: number;
  cumulative_flow_tl: number;
  end_aum_tl: number | null;
  end_investors: number | null;
  investor_delta: number | null;
}

export interface FundCashFlow {
  summary: {
    net_flow_30d_tl: number | null;
    net_flow_90d_tl: number | null;
    net_flow_1y_tl: number | null;
    investor_delta_30d: number | null;
    investor_delta_90d: number | null;
    investor_delta_1y: number | null;
  };
  monthly: MonthlyFlowPoint[];
}

export interface ManagerFundItem {
  fund_code: string;
  title: string;
  fund_type?: string;
  category?: string;
  category_label: string;
  founder?: string | null;
  is_liquidated?: boolean;
  portfolio_size: number | null;
  person_count?: number | null;
  ret_1m?: number | null;
  ret_1y: number | null;
  ret_3y?: number | null;
  sharpe_1y?: number | null;
  max_drawdown_1y?: number | null;
  risk_value?: number | null;
  score: number | null;
  appointed_date?: string | null;
}

export interface PortfolioManagerSummary {
  key: string;
  name: string;
  experience_years: number | null;
  licenses: string[];
  recent_roles: string;
  founders: string[];
  fund_count: number;
  active_fund_count: number;
  total_aum_tl: number;
  total_investors: number;
  avg_ret_1y: number | null;
  aum_weighted_ret_1y: number | null;
  avg_ret_3y: number | null;
  avg_sharpe_1y: number | null;
  avg_score: number | null;
  top_funds: Array<{
    fund_code: string;
    title: string;
    category_label: string;
    ret_1y: number | null;
    score: number | null;
    portfolio_size: number | null;
  }>;
}

export interface ManagersListResponse {
  total_managers: number;
  profiled_funds_count: number;
  items: PortfolioManagerSummary[];
}

export interface ManagerDetailResponse extends PortfolioManagerSummary {
  funds: ManagerFundItem[];
  category_breakdown: Array<{
    category_label: string;
    fund_count: number;
    aum_tl: number;
    share_pct: number;
  }>;
}

export interface FundDisclosureItem {
  id: string;
  index?: number | null;
  fund_code: string;
  fund_title?: string;
  company_name?: string | null;
  subject: string;
  summary: string;
  publish_datetime: string;
  url: string;
  source?: string;
  scope?: "portfolio" | "watchlist";
  category: "pdr" | "prospectus_fee" | "special_event" | "performance_dividend" | "general" | "noise";
  category_label: string;
  is_important: boolean;
}

export interface FundDisclosuresResponse {
  fund_code: string;
  days_back: number;
  source: string;
  count: number;
  disclosures: FundDisclosureItem[];
}

export interface ExposureSlice {
  label: string;
  pct: number;
}

export interface ExposureCountrySlice {
  code: string;
  label: string;
  pct: number;
}

export interface ExposureAssetClassSlice {
  key: string;
  label: string;
  pct: number;
}

export interface LookthroughFundRef {
  fund_code: string;
  weight_pct: number;
  source: "kap_pdf" | "tefas_alloc" | string;
}

export interface LookthroughInstrumentRef {
  canonical_key: string;
  ticker: string;
  name: string;
  asset_class: string;
  sector_tr?: string | null;
  direct_pct: number;
  indirect_pct: number;
  total_pct: number;
}

export interface FundExposureBreakdown {
  sectors: ExposureSlice[];
  countries: ExposureCountrySlice[];
  asset_classes: ExposureAssetClassSlice[];
  lookthrough_funds: LookthroughFundRef[];
  lookthrough_instruments: LookthroughInstrumentRef[];
  coverage_pct: number;
}

export interface ExposureFacetsResponse {
  parsed_funds_count: number;
  sectors: Array<{ label: string; fund_count: number; max_pct: number }>;
  countries: Array<{ code: string; label: string; fund_count: number; max_pct: number }>;
  asset_classes: Array<{ key: string; label: string; fund_count: number; max_pct: number }>;
}

export interface FundByExposureItem {
  fund_code: string;
  title: string;
  fund_type: string;
  category?: string;
  category_label: string;
  founder: string | null;
  portfolio_size: number | null;
  ret_1m: number | null;
  ret_1y: number | null;
  risk_value: number | null;
  score: number | null;
  exposure_pct: number;
  match_summary: string;
  top_sectors: ExposureSlice[];
  has_lookthrough: boolean;
  lookthrough_count: number;
}

export interface FundsByExposureResponse {
  parsed_funds_count: number;
  total: number;
  items: FundByExposureItem[];
}

export interface FundDetail {
  unverified_price_breaks?: Array<{ date: string; price_factor: number }>;
  fund_code: string;
  title: string;
  fund_type: string;
  category?: string;
  category_label?: string;
  founder?: string | null;
  risk_value?: number | null;
  risk_source?: string;
  stopaj_bucket?: string;
  is_watchlisted?: boolean;
  profile: Record<string, unknown>;
  metrics: {
    latest_date?: string | null;
    latest_price?: number | null;
    portfolio_size?: number | null;
    person_count?: number | null;
    ret_1d?: number | null;
    ret_1w?: number | null;
    ret_1m?: number | null;
    ret_3m?: number | null;
    ret_6m?: number | null;
    ret_ytd?: number | null;
    ret_1y?: number | null;
    ret_3y?: number | null;
    ret_5y?: number | null;
    volatility_1y?: number | null;
    sharpe_1y?: number | null;
    sortino_1y?: number | null;
    positive_days_pct?: number | null;
    max_drawdown_1y?: number | null;
    max_drawdown_all?: number | null;
  };
  scorecard?: FundScorecard;
  cash_flow?: FundCashFlow;
  history: FundHistoryPoint[];
  allocation_date: string | null;
  allocation: Record<string, number> | null;
  allocation_named?: NamedAllocation[];
  allocation_history?: AllocationHistoryPoint[];
  holdings_report: FundHoldingsReport | null;
  holdings_history?: FundHoldingsReport[];
  exposure_breakdown?: FundExposureBreakdown | null;
  recent_disclosures?: FundDisclosureItem[];
  user_transactions: Transaction[];
}
