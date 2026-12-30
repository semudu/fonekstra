export interface EnricherStatus {
  running: boolean;
  paused: boolean;
  phase: string;
  current_fund: string | null;
  current_action: string;
  processed_session: number;
  errors_session: number;
  last_completed_fund: string | null;
  last_error: string | null;
  started_at: string | null;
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
  expected_market_date?: string | null;
  is_awaiting_today?: boolean;
  market_latest_date?: string | null;
  market_active_total?: number;
  market_today_priced?: number;
  open_today_priced?: number;
  market_profiles_ready?: number;
  market_tefas_details_ready?: number;
  enricher?: EnricherStatus;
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
  group?: "market" | "portfolio";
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
  enricher?: EnricherStatus;
}

export interface TelemetryFreshness {
  expected_market_date?: string | null;
  is_awaiting_today?: boolean;
  market_latest_date: string | null;
  market_active_total: number;
  market_today_priced: number;
  market_today_pct: number;
  open_today_priced: number;
  open_funds_count: number;
  market_profiles_ready: number;
}

export interface ScheduleConfig {
  daily_prices_market_min: number;
  daily_prices_offhours_min: number;
  benchmarks_hours: number;
  kap_disclosures_hours: number;
  monthly_pdr_hours: number;
  auto_resolve_instruments: boolean;
  holdings_scope: "all" | "portfolio";
  holdings_history_months: number;
}

export interface ScheduleResponse {
  schedule: ScheduleConfig;
  defaults: ScheduleConfig;
}

export interface TelemetryMonitor {
  key: string;
  title: string;
  source: string;
  cadence: string;
  status: "running" | "ok" | "waiting" | "partial" | "paused";
  last_run_at: string | null;
  next_run_in_s: number | null;
  summary: string;
  detail: string;
}

export interface TelemetryOverview {
  storage: TelemetryStorage;
  targets: TelemetryTarget[];
  monitors?: TelemetryMonitor[];
  archive_done_count?: number;
  archive_all_done?: boolean;
  runtime: TelemetryRuntime;
  freshness?: TelemetryFreshness;
}

export interface ActivityResponse {
  logs: ActivityLogEntry[];
  sources: DataSourceInfo[];
  hydration: HydrationStatus;
  telemetry?: TelemetryOverview;
}

export interface McpTokenMeta {
  id: string;
  label: string;
  prefix: string;
  created_at: string | null;
  last_used_at: string | null;
}

export interface SecurityStatus {
  password_enabled: boolean;
  locked: boolean;
  authenticated: boolean;
  vault_encrypted_on_disk: boolean;
  mcp_token_count: number;
  mcp_auth_required: boolean;
  mcp_tokens: McpTokenMeta[];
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
