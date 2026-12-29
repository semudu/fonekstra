import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const tlFormatter = new Intl.NumberFormat("tr-TR", {
  style: "currency",
  currency: "TRY",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const tlCompactFormatter = new Intl.NumberFormat("tr-TR", {
  minimumFractionDigits: 0,
  maximumFractionDigits: 0,
});

const numFormatter = new Intl.NumberFormat("tr-TR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
});

export function formatTL(val: number | null | undefined, masked = false): string {
  if (masked) return "₺••••••";
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return tlFormatter.format(val);
}

export function formatTLCompact(val: number | null | undefined, masked = false): string {
  if (masked) return "₺••••";
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${tlCompactFormatter.format(val)} ₺`;
}

export function formatPct(val: number | null | undefined, withSign = true): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  const sign = withSign && val > 0 ? "+" : "";
  return `${sign}%${val.toFixed(2).replace(".", ",")}`;
}

export function formatUnits(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return numFormatter.format(val);
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const parts = iso.slice(0, 10).split("-");
  if (parts.length !== 3) return iso;
  return `${parts[2]}.${parts[1]}.${parts[0]}`;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || Number.isNaN(seconds)) return "—";
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} sn`;
  const m = Math.floor(s / 60);
  const remS = s % 60;
  if (m < 60) return remS > 0 ? `${m} dk ${remS} sn` : `${m} dk`;
  const h = Math.floor(m / 60);
  const remM = m % 60;
  return remM > 0 ? `${h} sa ${remM} dk` : `${h} sa`;
}

export function pnlColorClass(val: number | null | undefined): string {
  if (val === null || val === undefined || Math.abs(val) < 0.005) {
    return "text-[var(--fg-muted)]";
  }
  return val > 0 ? "text-[var(--positive)]" : "text-[var(--negative)]";
}

export const TAX_SOURCE_LABELS: Record<string, string> = {
  tx_override: "İşlem özel",
  portfolio_override: "Portföy özel",
  fund_override: "Fon özel",
  auto_rule: "CBK kuralı",
  default_fallback: "Varsayılan",
};

export const BENCHMARK_META: Record<string, { label: string; color: string }> = {
  PORTFOLIO: { label: "Portföy (TWR)", color: "#0f766e" },
  CPI_TR: { label: "TÜFE (TCMB)", color: "#6366f1" },
  USD_TRY: { label: "USD / TRY", color: "#2563eb" },
  EUR_TRY: { label: "EUR / TRY", color: "#0891b2" },
  GOLD_TRY: { label: "Gram Altın", color: "#d97706" },
  BIST100: { label: "BIST 100", color: "#e11d48" },
};
