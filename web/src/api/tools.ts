import { qs, req } from "./client";
import type {
  BacktestAllocation,
  BacktestResponse,
  DcaResponse,
  LumpSumResponse,
  RiskReturnMapResponse,
  SimilarFundsResponse,
} from "../types";

export const toolsApi = {
  simulateLumpSum: (payload: {
    fund_code: string;
    amount_tl: number;
    start_date: string;
    end_date?: string;
  }) =>
    req<LumpSumResponse>("/api/v1/tools/lump-sum", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  simulateDca: (payload: {
    fund_code: string;
    monthly_amount_tl: number;
    start_date: string;
    end_date?: string;
    day_of_month?: number;
    inflation_adjust?: boolean;
  }) =>
    req<DcaResponse>("/api/v1/tools/dca", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  backtestPortfolio: (payload: {
    allocations: BacktestAllocation[];
    start_date: string;
    end_date?: string;
    initial_capital_tl?: number;
    rebalance?: "none" | "monthly" | "quarterly" | "yearly";
  }) =>
    req<BacktestResponse>("/api/v1/tools/backtest", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getRiskReturnMap: (params: {
    scope?: string;
    category?: string;
    min_aum?: number;
    period?: string;
  }) => req<RiskReturnMapResponse>(`/api/v1/tools/risk-return-map${qs(params)}`),

  findSimilarFunds: (fundCode: string, days = 365, limit = 10) =>
    req<SimilarFundsResponse>(
      `/api/v1/tools/similar/${encodeURIComponent(fundCode.trim().toUpperCase())}${qs({
        days,
        limit,
      })}`
    ),
};
