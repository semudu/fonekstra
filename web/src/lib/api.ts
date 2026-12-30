import { fundsApi } from "../api/funds";
import { portfolioApi } from "../api/portfolio";
import { systemApi } from "../api/system";
import { toolsApi } from "../api/tools";

export * from "../types";

export const api = {
  ...portfolioApi,
  ...fundsApi,
  ...systemApi,
  ...toolsApi,
};
