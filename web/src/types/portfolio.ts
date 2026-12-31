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

export interface RealizedEvent {
  buy_date: string;
  sell_date: string;
  holding_days?: number;
  units: number;
  cost_price: number;
  sell_price: number;
  cost_basis_tl?: number;
  gross_pnl_tl: number;
  tax_rate_pct: number;
  tax_source: string;
  tax_tl: number;
  net_pnl_tl: number;
}

export interface Position {
  fund_code: string;
  title?: string;
  tax_class?: string;
  category?: string;
  category_label?: string;
  is_participation?: boolean;
  is_tax_exempt?: boolean;
  daily_change_pct?: number | null;
  weekly_change_pct?: number | null;
  monthly_change_pct?: number | null;
  latest_date?: string | null;
  has_today_price?: boolean | null;
  sparkline_1y?: number[];
  open_units: number;
  avg_cost_price: number;
  cost_basis_tl: number;
  current_price?: number | null;
  price_available?: boolean;
  weighted_avg_holding_days?: number;
  first_buy_date?: string | null;
  last_sell_date?: string | null;
  realized_avg_holding_days?: number | null;
  total_span_days?: number | null;
  realized_trades_count?: number;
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
  realized_events?: RealizedEvent[];
}

export interface BreakdownRow {
  label: string;
  value_tl: number;
  pct: number;
}

export interface PortfolioBreakdown {
  by_category: BreakdownRow[];
  by_asset_class: BreakdownRow[];
  participation_pct: number;
}

export interface PeriodKpi {
  pnl_tl: number;
  return_pct: number | null;
}

export interface CalendarYearReturn {
  year: number;
  in_progress: boolean;
  start_value_tl: number;
  net_flow_tl: number;
  end_value_tl: number;
  gain_tl: number;
  return_pct: number | null;
  price_estimated?: boolean;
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
  breakdown?: PortfolioBreakdown;
  period_kpis?: {
    day: PeriodKpi;
    week: PeriodKpi;
    month: PeriodKpi;
  };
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
  calendar_years?: CalendarYearReturn[];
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
  canonical_key?: string;
  isin?: string | null;
  ticker?: string | null;
  name?: string;
  raw_name?: string;
  asset_class?: string;
  sector?: string | null;
  sector_tr?: string | null;
  exchange?: string | null;
  maturity_date?: string | null;
  coupon_pct?: number | null;
  linked_fund_code?: string | null;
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

export interface PortfolioScoreSubItem {
  score: number;
  weight: number;
  label: string;
}

export interface PortfolioScoreBreakdown {
  score: number;
  fund_quality: PortfolioScoreSubItem;
  risk_adjusted: PortfolioScoreSubItem;
  diversification: PortfolioScoreSubItem;
  cost_tax: PortfolioScoreSubItem;
  strengths: string[];
  weaknesses: string[];
}

export interface PortfolioRiskProfile {
  display_spk_risk: number | null;
  weighted_spk_risk: number | null;
  realized_spk_risk: number | null;
  weighted_fund_volatility_pct: number | null;
  portfolio_volatility_pct: number | null;
  diversification_benefit_pct: number | null;
  risk_label: string;
}

export interface PortfolioStabilityMetrics {
  volatility_1y: number | null;
  sharpe_1y: number | null;
  sortino_1y: number | null;
  max_drawdown_pct: number | null;
  current_drawdown_pct: number | null;
  positive_days_pct: number | null;
  best_month: { month: string; return_pct: number } | null;
  worst_month: { month: string; return_pct: number } | null;
  twr_return_pct: number | null;
  effective_positions_count: number;
  points: number;
}

export interface PortfolioCostAndLiquidity {
  weighted_ter_pct: number | null;
  estimated_annual_fee_tl: number | null;
  tax_exempt_pct: number;
  taxable_pct: number;
  estimated_tax_tl: number;
  weighted_sell_valor_days: number | null;
  liquidity_buckets: Array<{ label: string; pct: number; value_tl: number }>;
}

export interface PortfolioAttributionRow {
  fund_code: string;
  title: string;
  category: string;
  weight_pct: number;
  return_pct: number;
  pnl_tl: number;
  impact_pp: number;
}

export interface PortfolioLookthroughExposure {
  sectors: Array<{ label: string; pct: number; value_tl: number }>;
  countries: Array<{ code: string; label: string; pct: number; value_tl: number }>;
  asset_classes: Array<{ key: string; label: string; pct: number; value_tl: number }>;
  founders: Array<{ label: string; pct: number; value_tl: number; fund_count: number }>;
  covered_pdf_pct: number;
  lookthrough_funds_expanded: number;
}

export interface PortfolioMarketPulseFund {
  fund_code: string;
  title: string;
  category: string;
  weight_pct: number;
  net_flow_30d_tl: number | null;
  flow_30d_pct: number | null;
  investor_delta_30d: number | null;
  net_flow_90d_tl: number | null;
  flow_90d_pct: number | null;
  investor_delta_90d: number | null;
  portfolio_size: number | null;
  person_count: number | null;
}

export interface PortfolioMarketPulse {
  weighted_flow_30d_pct: number | null;
  total_funds_net_flow_30d_tl: number;
  total_funds_investor_delta_30d: number;
  weighted_flow_90d_pct: number | null;
  total_funds_net_flow_90d_tl: number;
  total_funds_investor_delta_90d: number;
  funds_with_inflow: number;
  funds_with_outflow: number;
  per_fund: PortfolioMarketPulseFund[];
}

export interface PortfolioRadarInsight {
  severity: "positive" | "info" | "warn";
  title: string;
  detail: string;
}

export interface PortfolioScorecard {
  portfolio: string;
  as_of_date: string | null;
  has_open_positions: boolean;
  score: number | null;
  score_breakdown: PortfolioScoreBreakdown | null;
  risk_profile: PortfolioRiskProfile | null;
  stability_metrics: PortfolioStabilityMetrics | null;
  cost_and_liquidity: PortfolioCostAndLiquidity | null;
  attribution: {
    total: PortfolioAttributionRow[];
    day: PortfolioAttributionRow[];
    week: PortfolioAttributionRow[];
    month: PortfolioAttributionRow[];
  };
  lookthrough_exposure: PortfolioLookthroughExposure | null;
  market_pulse: PortfolioMarketPulse | null;
  radar_insights: PortfolioRadarInsight[];
  xray: {
    pairs: XrayPair[];
    top_instruments: XrayInstrument[];
    fixed_income_summary?: {
      total_weight_pct: number;
      weighted_avg_maturity_years: number | null;
      currency_breakdown_pct: Record<string, number>;
    } | null;
    funds_with_holdings: string[];
    funds_missing_holdings: string[];
    warnings: string[];
  } | null;
}

export interface XrayResponse {
  portfolio: string;
  total_market_value_tl?: number;
  holdings_covered_pct?: number;
  fund_weights_pct?: Record<string, number>;
  overlap_matrix?: Record<string, Record<string, number>>;
  top_instruments: XrayInstrument[];
  asset_class_exposure?: Record<string, number>;
  sector_exposure?: Record<string, number>;
  fixed_income_summary?: {
    total_weight_pct: number;
    weighted_avg_maturity_years: number | null;
    currency_breakdown_pct: Record<string, number>;
  } | null;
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

export interface NotificationAlertItem {
  id: string;
  index?: number | null;
  fund_code: string;
  fund_title?: string;
  scope?: "portfolio" | "watchlist";
  category?: string;
  category_label?: string;
  is_important?: boolean;
  publish_datetime?: string;
  title?: string;
  subject?: string;
  summary?: string;
  url?: string;
  source?: string;
  [k: string]: unknown;
}

export interface AlertsResponse {
  funds: string[];
  portfolio_funds?: string[];
  watchlist_funds?: string[];
  checked_at?: string;
  expected: Array<{
    fund_code?: string;
    fund_name?: string;
    subject?: string;
    start_date?: string;
    end_date?: string;
    year?: string;
    period?: string;
    [k: string]: unknown;
  }>;
  recent_important: NotificationAlertItem[];
  seen_ids?: string[];
}
