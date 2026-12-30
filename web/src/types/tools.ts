import type { BenchmarkMetric, BenchmarkPoint } from "./portfolio";

export interface LumpSumAlternative {
  available: boolean;
  final_value_tl: number | null;
  return_pct: number | null;
  diff_tl: number | null;
}

export interface LumpSumResponse {
  fund_code: string;
  amount_tl: number;
  start_date: string;
  end_date: string;
  start_price: number;
  end_price: number;
  units: number;
  final_value_tl: number;
  nominal_pnl_tl: number;
  nominal_return_pct: number;
  cagr_pct: number | null;
  real_value_tl: number | null;
  real_return_pct: number | null;
  max_drawdown_pct: number;
  alternatives: Record<string, LumpSumAlternative>;
  series: Array<{
    date: string;
    fund_tl: number;
    gold_try_tl: number | null;
    usd_try_tl: number | null;
    bist100_tl: number | null;
    cpi_tr_tl: number | null;
  }>;
}

export interface DcaResponse {
  fund_code: string;
  monthly_amount_tl: number;
  inflation_adjust: boolean;
  start_date: string;
  end_date: string;
  months_count: number;
  total_invested_tl: number;
  final_value_tl: number;
  nominal_pnl_tl: number;
  nominal_return_pct: number;
  avg_cost_price: number;
  latest_price: number;
  total_units: number;
  xirr_pct: number | null;
  real_return_pct: number | null;
  gold_final_value_tl: number | null;
  usd_final_value_tl: number | null;
  series: Array<{
    date: string;
    invested_tl: number;
    fund_value_tl: number;
    gold_value_tl: number | null;
    usd_value_tl: number | null;
  }>;
}

export interface BacktestAllocation {
  fund_code: string;
  weight_pct: number;
}

export interface BacktestResponse {
  start_date: string;
  end_date: string;
  initial_capital_tl: number;
  final_value_tl: number;
  total_return_pct: number;
  cagr_pct: number | null;
  real_return_pct: number | null;
  volatility_pct: number | null;
  max_drawdown_pct: number;
  sharpe: number | null;
  rebalance: string;
  rebalance_count: number;
  final_weights: Array<{
    fund_code: string;
    target_pct: number;
    final_pct: number;
    final_value_tl: number;
  }>;
  benchmarks: Record<string, BenchmarkMetric>;
  benchmark_series: Record<string, BenchmarkPoint[]>;
  series: Array<{
    date: string;
    value_tl: number;
    index: number;
    drawdown_pct: number;
  }>;
}

export interface RiskReturnPoint {
  fund_code: string;
  title: string;
  fund_type: string;
  category: string;
  category_label: string;
  founder: string | null;
  volatility_1y: number;
  return_pct: number;
  portfolio_size: number;
  risk_value: number | null;
  score: number | null;
  is_held: boolean;
}

export interface RiskReturnMapResponse {
  as_of_date: string;
  scope: string;
  period: string;
  count: number;
  median_vol: number | null;
  median_ret: number | null;
  benchmark_refs: Record<string, number | null>;
  points: RiskReturnPoint[];
}

export interface SimilarFundItem {
  fund_code: string;
  title: string;
  fund_type: string;
  category: string;
  category_label: string;
  founder: string | null;
  correlation: number;
  overlap_days: number;
  holdings_overlap_pct: number | null;
  ret_1y: number | null;
  volatility_1y: number | null;
  portfolio_size: number | null;
  risk_value: number | null;
  score: number | null;
}

export interface SimilarFundsResponse {
  as_of_date: string;
  days: number;
  target: {
    fund_code: string;
    title: string;
    category?: string;
    category_label?: string;
    founder?: string | null;
    ret_1y?: number | null;
    volatility_1y?: number | null;
    risk_value?: number | null;
  };
  compared_count: number;
  most_similar: SimilarFundItem[];
  best_diversifiers: SimilarFundItem[];
}
