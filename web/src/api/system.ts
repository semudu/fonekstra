import { qs, req } from "./client";
import type {
  ActivityResponse,
  EnricherStatus,
  HydrationStatus,
  McpTokenMeta,
  ScheduleConfig,
  ScheduleResponse,
  SecurityStatus,
  SystemStatus,
} from "../types";

export interface DesktopStatus {
  version: string;
  autostart: {
    enabled: boolean;
    platform: "windows" | "macos" | "linux";
    command: string[];
    frozen_bundle: boolean;
  };
  ui_url: string;
  mcp_url: string;
  log_file: string;
}

export interface UpdateCheckResult {
  current_version: string;
  latest_version: string;
  update_available: boolean;
  release_url: string;
  release_notes: string;
  published_at: string | null;
  source: string;
  can_self_update: boolean;
  checked_ok: boolean;
  error?: string;
}

export interface McpClientInfo {
  id: string;
  name: string;
  installed: boolean;
  registered: boolean;
  server_key: string;
  config_path: string;
  format: "json" | "toml";
  mcp_url: string;
}

export const systemApi = {
  getSystem: () => req<SystemStatus>("/api/v1/system"),

  getDesktopStatus: () => req<DesktopStatus>("/api/v1/system/desktop"),

  setAutostart: (enabled: boolean) =>
    req<{ enabled: boolean; platform: string }>("/api/v1/system/autostart", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    }),

  checkUpdate: (force = false) =>
    req<UpdateCheckResult>(`/api/v1/system/update-check${qs({ force })}`),

  listMcpClients: () =>
    req<{ mcp_url: string; clients: McpClientInfo[] }>("/api/v1/system/mcp-clients"),

  registerMcpClient: (clientId: string = "all", bearerToken?: string) =>
    req<Record<string, unknown>>("/api/v1/system/mcp-clients/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        client_id: clientId,
        bearer_token: bearerToken || undefined,
      }),
    }),

  unregisterMcpClient: (clientId: string) =>
    req<Record<string, unknown>>("/api/v1/system/mcp-clients/unregister", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_id: clientId }),
    }),

  getHydrationStatus: () => req<HydrationStatus>("/api/v1/hydration/status"),

  startHydration: (includeBackfill = true) =>
    req<HydrationStatus>("/api/v1/hydration/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ include_backfill: includeBackfill }),
    }),

  pauseEnrichment: () => req<EnricherStatus>("/api/v1/enrichment/pause", { method: "POST" }),

  resumeEnrichment: () => req<EnricherStatus>("/api/v1/enrichment/resume", { method: "POST" }),

  getSchedule: () => req<ScheduleResponse>("/api/v1/schedule"),

  updateSchedule: (patch: Partial<ScheduleConfig>) =>
    req<ScheduleResponse>("/api/v1/schedule", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    }),

  getActivity: (limit = 120) => req<ActivityResponse>(`/api/v1/activity${qs({ limit })}`),

  getSecurityStatus: () => req<SecurityStatus>("/api/v1/security/status"),

  enablePassword: (password: string) =>
    req<SecurityStatus>("/api/v1/security/password/enable", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password }),
    }),

  disablePassword: (password: string) =>
    req<SecurityStatus>("/api/v1/security/password/disable", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password }),
    }),

  unlockVault: (password: string) =>
    req<SecurityStatus>("/api/v1/security/unlock", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password }),
    }),

  lockVault: () => req<SecurityStatus>("/api/v1/security/lock", { method: "POST" }),

  createMcpToken: (label: string) =>
    req<{ token: string; item: McpTokenMeta }>("/api/v1/security/tokens", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label }),
    }),

  revokeMcpToken: (tokenId: string) =>
    req<{ id: string; removed: boolean }>(`/api/v1/security/tokens/${tokenId}`, {
      method: "DELETE",
    }),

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
