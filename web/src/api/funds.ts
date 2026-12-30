import { qs, req } from "./client";
import type {
  CatalogFund,
  ExposureFacetsResponse,
  FoundersResponse,
  FundCompareResponse,
  FundDatePrice,
  FundDetail,
  FundDisclosuresResponse,
  FundFlowsResponse,
  FundHoldingsReport,
  FundsByExposureResponse,
  InstrumentDetail,
  InstrumentSearchItem,
  ManagerDetailResponse,
  ManagersListResponse,
  NewFundsResponse,
  ScreenerParams,
  ScreenerResponse,
} from "../types";

export const fundsApi = {
  searchFunds: (q = "", limit = 25) =>
    req<{ funds: CatalogFund[]; count: number }>(`/api/v1/funds/search${qs({ q, limit })}`),

  getFundPriceForDate: (fundCode: string, txDate: string, fetchLive = true) =>
    req<FundDatePrice>(
      `/api/v1/funds/${encodeURIComponent(fundCode.trim().toUpperCase())}/price${qs({
        date: txDate,
        fetch_live: fetchLive,
      })}`
    ),

  screenFunds: (params: ScreenerParams) =>
    req<ScreenerResponse>(`/api/v1/funds/screener${qs({ ...params })}`),

  exportScreenerUrl: (params: ScreenerParams) =>
    `/api/v1/funds/screener/export${qs({ ...params })}`,

  getNewFunds: (days = 90, fundType?: string, limit = 50) =>
    req<NewFundsResponse>(`/api/v1/funds/new${qs({ days, fund_type: fundType, limit })}`),

  getFundFlows: (days = 30, fundType?: string, direction = "all", limit = 30) =>
    req<FundFlowsResponse>(
      `/api/v1/funds/flows${qs({ days, fund_type: fundType, direction, limit })}`
    ),

  getFounders: (fundType?: string) =>
    req<FoundersResponse>(`/api/v1/funds/founders${qs({ fund_type: fundType })}`),

  compareFunds: (codes: string[], days = 365) =>
    req<FundCompareResponse>(`/api/v1/funds/compare${qs({ codes: codes.join(","), days })}`),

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

  getFundDisclosures: (
    fundCode: string,
    opts?: { days?: number; fetchLive?: boolean; importantOnly?: boolean; limit?: number }
  ) =>
    req<FundDisclosuresResponse>(
      `/api/v1/funds/${encodeURIComponent(fundCode.trim().toUpperCase())}/disclosures${qs({
        days: opts?.days ?? 180,
        fetch_live: opts?.fetchLive ?? false,
        important_only: opts?.importantOnly ?? false,
        limit: opts?.limit ?? 25,
      })}`
    ),

  syncFundHoldingsHistory: (fundCode: string, months = 6) =>
    req<{ fund_code: string; fetched: number; holdings_history: FundHoldingsReport[] }>(
      `/api/v1/funds/${encodeURIComponent(fundCode.trim().toUpperCase())}/holdings/sync-history${qs({
        months,
      })}`,
      { method: "POST" }
    ),

  listManagers: (params?: { q?: string; sort_by?: string; sort_desc?: boolean; limit?: number }) =>
    req<ManagersListResponse>(`/api/v1/managers${qs({ ...params })}`),

  getManagerDetail: (managerName: string) =>
    req<ManagerDetailResponse>(`/api/v1/managers/${encodeURIComponent(managerName.trim())}`),

  searchInstruments: (params?: { q?: string; asset_class?: string; sector?: string; limit?: number }) =>
    req<{ items: InstrumentSearchItem[]; count: number }>(
      `/api/v1/instruments/search${qs({ ...params })}`
    ),

  getInstrumentDetail: (key: string, includeChart = true) =>
    req<InstrumentDetail>(
      `/api/v1/instruments/${encodeURIComponent(key.trim())}${qs({ include_chart: includeChart })}`
    ),

  resolveInstruments: (fundCode?: string, limit = 25) =>
    req<{ resolved: number; network_calls: number }>(
      `/api/v1/instruments/resolve${qs({ fund_code: fundCode, limit })}`,
      { method: "POST" }
    ),

  getExposureFacets: () => req<ExposureFacetsResponse>("/api/v1/instruments/facets"),

  findFundsByExposure: (params: {
    sector?: string;
    country?: string;
    asset_class?: string;
    instrument?: string;
    min_weight_pct?: number;
    limit?: number;
  }) => req<FundsByExposureResponse>(`/api/v1/funds/by-exposure${qs({ ...params })}`),
};
